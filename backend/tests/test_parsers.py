from datetime import datetime, timezone

import pytest

from app.services.format_detector import detect_log_format
from app.services.log_parser import parse_log_file, parse_txt_logs
from app.services.parser_exceptions import (
    AmbiguousMappingError,
    CustomRegexError,
    EmptyFileError,
    FormatDetectionError,
    UnsafeContentError,
    UnsupportedFormatError,
)


def test_txt_pattern_a_and_level_normalization():
    content = (
        "2026-12-18 15:30:00 ERROR payment.py Database connection failed\n"
        "2026-12-18 15:31:00 WARN cache.py Cache near capacity\n"
        "2026-12-18 15:32:00 FATAL server.py Out of memory\n"
    )
    result = parse_log_file(filename="app.txt", content=content)
    assert result["detected_format"] == "txt"
    assert result["detected_pattern_or_mapping"].pattern_name == "pattern_a_standard"
    assert result["successfully_parsed_records"] == 3
    assert result["invalid_records"] == 0
    assert result["valid_records"][0]["timestamp"] == datetime(2026, 12, 18, 15, 30, 0)
    assert result["valid_records"][0]["level"] == "ERROR"
    assert result["valid_records"][0]["source"] == "payment.py"
    assert result["valid_records"][0]["message"] == "Database connection failed"
    assert result["valid_records"][1]["level"] == "WARNING"
    assert result["valid_records"][2]["level"] == "CRITICAL"


def test_txt_pattern_b_level_first():
    content = (
        "[ERROR] 2026-12-18 15:30:00 - Database connection failed\n"
        "[WARN] 2026-12-18 15:31:00 auth.py - Token expired\n"
    )
    result = parse_log_file(filename="service.log", content=content)
    assert result["detected_format"] == "txt"
    assert result["detected_pattern_or_mapping"].pattern_name == "pattern_b_level_first"
    assert result["successfully_parsed_records"] == 2
    assert result["valid_records"][0]["source"] is None
    assert result["valid_records"][0]["level"] == "ERROR"
    assert result["valid_records"][0]["message"] == "Database connection failed"
    assert result["valid_records"][1]["level"] == "WARNING"
    assert result["valid_records"][1]["source"] == "auth.py"
    assert result["partially_parsed_records"] == 1


def test_txt_pattern_c_pipe_delimited():
    content = (
        "2026-12-18T15:30:00Z | ERROR | payment.py | Database connection failed\n"
        "2026-12-18T15:31:00+05:30 | FATAL | worker.py | Crash loop\n"
    )
    result = parse_log_file(filename="pipe.txt", content=content)
    assert result["detected_format"] == "txt"
    assert result["detected_pattern_or_mapping"].pattern_name == "pattern_c_pipe_delimited"
    assert result["successfully_parsed_records"] == 2
    assert result["valid_records"][0]["timestamp"] == datetime(
        2026, 12, 18, 15, 30, 0, tzinfo=timezone.utc
    )
    assert result["valid_records"][1]["level"] == "CRITICAL"


def test_txt_pattern_d_bracketed_level_source():
    content = (
        "2026-12-18 15:30:00 [ERROR] [payment.py] Database connection failed\n"
        "2026-12-18 15:31:00 [INFO] [auth.py] User logged in\n"
    )
    result = parse_log_file(filename="bracketed.txt", content=content)
    assert result["detected_format"] == "txt"
    assert (
        result["detected_pattern_or_mapping"].pattern_name
        == "pattern_d_bracketed_level_source"
    )
    assert result["successfully_parsed_records"] == 2
    assert result["valid_records"][0]["source"] == "payment.py"
    assert result["valid_records"][1]["level"] == "INFO"


def test_backward_compatible_parse_txt_logs():
    content = (
        "2026-12-18 15:30:00 ERROR payment.py Database connection failed\n"
        "not a valid log line\n"
        "2026-12-18 15:31:00 WARN worker.py High latency\n"
    )
    legacy = parse_txt_logs(content)
    assert legacy["total_lines"] == 3
    assert legacy["successful_lines"] == 2
    assert legacy["invalid_lines"] == [2]
    assert len(legacy["parsed_logs"]) == 2
    assert legacy["parsed_logs"][1]["level"] == "WARNING"


def test_csv_column_aliases_and_missing_optional_fields():
    content = (
        "time,severity,service,msg\n"
        "2026-12-18 15:30:00,ERROR,payment.py,Database connection failed\n"
        ",WARN,,Slow query detected\n"
    )
    result = parse_log_file(filename="logs.csv", content=content)
    assert result["detected_format"] == "csv"
    assert result["successfully_parsed_records"] == 2
    assert result["complete_records"] == 1
    assert result["partially_parsed_records"] == 1
    assert result["valid_records"][1]["timestamp"] is None
    assert result["valid_records"][1]["source"] is None
    assert result["valid_records"][1]["level"] == "WARNING"


def test_csv_ambiguous_columns_and_custom_mapping():
    content = (
        "col_a,col_b,col_c,col_d\n"
        "2026-12-18T15:30:00Z,FATAL,billing,Charge failed\n"
    )
    with pytest.raises(AmbiguousMappingError):
        parse_log_file(filename="custom.csv", content=content)

    # Competing alias columns without exact canonical column should be flagged ambiguous
    competing = (
        "time,datetime,severity,msg\n"
        "2026-12-18 15:30:00,2026-12-18 15:30:00,ERROR,Duplicate time cols\n"
    )
    with pytest.raises(AmbiguousMappingError):
        parse_log_file(filename="competing.csv", content=competing)

    mapped = parse_log_file(
        filename="custom.csv",
        content=content,
        field_mapping={
            "timestamp": "col_a",
            "level": "col_b",
            "source": "col_c",
            "message": "col_d",
        },
    )
    assert mapped["successfully_parsed_records"] == 1
    assert mapped["valid_records"][0]["level"] == "CRITICAL"
    assert mapped["valid_records"][0]["source"] == "billing"

    # Semicolon-delimited CSV
    semi_csv = (
        "timestamp;level;source;message\n"
        "2026-12-18 15:30:00;ERROR;worker;Job crashed\n"
    )
    semi_res = parse_log_file(filename="semi.csv", content=semi_csv)
    assert semi_res["detected_format"] == "csv"
    assert semi_res["successfully_parsed_records"] == 1
    assert semi_res["valid_records"][0]["source"] == "worker"


def test_json_nested_dot_path_mapping():
    nested_json = (
        '{"meta": {"ts": "2026-12-18T15:30:00Z", "service": "orders"}, '
        '"sev": "ERR", "payload": {"text": "Order rejected"}}'
    )
    res = parse_log_file(
        filename="nested.json",
        content=nested_json,
        field_mapping={
            "timestamp": "meta.ts",
            "level": "sev",
            "source": "meta.service",
            "message": "payload.text",
        },
    )
    assert res["detected_format"] == "json"
    assert res["successfully_parsed_records"] == 1
    assert res["valid_records"][0]["level"] == "ERROR"
    assert res["valid_records"][0]["source"] == "orders"
    assert res["valid_records"][0]["message"] == "Order rejected"


def test_json_single_object_and_array():
    single = '{"datetime": "2026-12-18T15:30:00Z", "log_level": "WARN", "module": "api", "event": "Timeout"}'
    res_single = parse_log_file(filename="single.json", content=single)
    assert res_single["detected_format"] == "json"
    assert res_single["successfully_parsed_records"] == 1
    assert res_single["valid_records"][0]["level"] == "WARNING"

    arr = (
        '[{"timestamp": "2026-12-18 15:30:00", "level": "ERROR", "source": "db", "message": "Deadlock"}, '
        '{"timestamp": "bad-date", "level": "INFO", "source": "db", "message": "Bad ts"}, '
        '{"level": "INFO", "message": ""}]'
    )
    res_arr = parse_log_file(filename="batch.json", content=arr)
    assert res_arr["total_records"] == 3
    assert res_arr["successfully_parsed_records"] == 1
    assert res_arr["invalid_records"] == 2
    assert res_arr["parsing_errors"][0].record_number == 2
    assert "Invalid timestamp" in res_arr["parsing_errors"][0].reason
    assert res_arr["parsing_errors"][1].record_number == 3


def test_jsonl_parsing_with_malformed_line():
    content = (
        '{"ts": "2026-12-18T15:30:00Z", "lvl": "ERROR", "logger": "auth", "msg": "Denied"}\n'
        '{malformed json line}\n'
        '{"ts": "2026-12-18T15:31:00Z", "lvl": "FATAL", "msg": "Panic"}\n'
    )
    result = parse_log_file(filename="stream.jsonl", content=content)
    assert result["detected_format"] == "jsonl"
    assert result["total_records"] == 3
    assert result["successfully_parsed_records"] == 2
    assert result["invalid_records"] == 1
    assert result["parsing_errors"][0].line_number == 2
    assert result["valid_records"][1]["level"] == "CRITICAL"
    assert result["valid_records"][1]["source"] is None


def test_format_detection_does_not_trust_extension_alone():
    json_inside_txt = '[{"timestamp": "2026-12-18 15:30:00", "level": "INFO", "message": "Disguised JSON"}]'
    detected = detect_log_format("disguised.txt", json_inside_txt)
    assert detected.detected_format == "json"

    with pytest.raises(UnsupportedFormatError):
        detect_log_format("config.xml", "<logs><log>hi</log></logs>")

    with pytest.raises(FormatDetectionError):
        detect_log_format("notes.txt", "This is just random prose\nnot a log file")


def test_security_guards_and_custom_regex():
    with pytest.raises(EmptyFileError):
        parse_log_file(filename="empty.txt", content="   \n\t  ")

    with pytest.raises(UnsupportedFormatError):
        parse_log_file(filename="../../etc/passwd.txt", content="2026-12-18 15:30:00 INFO a b")

    deep_json = "[" * 25 + "{}" + "]" * 25
    with pytest.raises(UnsafeContentError):
        parse_log_file(filename="deep.json", content=deep_json)

    with pytest.raises(CustomRegexError):
        parse_log_file(
            filename="custom.txt",
            content="abc",
            custom_regex=r"^(?P<level>\w+)$",  # Missing message group
        )

    custom_content = "2026-12-18 15:30:00 :: WARN :: orders :: Retry scheduled\n"
    res = parse_log_file(
        filename="custom.txt",
        content=custom_content,
        custom_regex=r"^(?P<timestamp>\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) :: (?P<level>\w+) :: (?P<source>\S+) :: (?P<message>.+)$",
    )
    assert res["successfully_parsed_records"] == 1
    assert res["valid_records"][0]["level"] == "WARNING"
    assert res["detected_pattern_or_mapping"].custom_regex_used is True
    assert res["detected_patterns"] == ["custom_regex"]
    assert res["pattern_distribution"] == {"custom_regex": 1}


def test_mixed_txt_patterns_reports_all_detected_patterns_and_distribution():
    content = (
        "2026-12-18 15:30:00 ERROR payment.py Database connection failed\n"
        "[ERROR] 2026-12-18 15:31:00 - Authentication failed\n"
        "2026-12-18T15:32:00Z | WARN | cache.py | Cache near capacity\n"
        "2026-12-18 15:33:00 [INFO] [api.py] Request completed\n"
        "2026-12-18 15:34:00 [DEBUG] [api.py] Health check passed\n"
    )
    result = parse_log_file(filename="mixed_patterns.txt", content=content)

    assert result["detected_format"] == "txt"
    assert result["total_records"] == 5
    assert result["successfully_parsed_records"] == 5
    assert result["invalid_records"] == 0
    assert result["complete_records"] == 4
    assert result["partially_parsed_records"] == 1

    expected_distribution = {
        "pattern_a_standard": 1,
        "pattern_b_level_first": 1,
        "pattern_c_pipe_delimited": 1,
        "pattern_d_bracketed_level_source": 2,
    }
    assert result["pattern_distribution"] == expected_distribution
    assert sum(result["pattern_distribution"].values()) == result["successfully_parsed_records"]
    assert set(result["detected_patterns"]) == set(expected_distribution.keys())
    assert result["detected_pattern_or_mapping"].pattern_name == "mixed_txt_patterns"
    assert result["detected_pattern_or_mapping"].detected_patterns == result["detected_patterns"]
    assert result["detected_pattern_or_mapping"].pattern_distribution == expected_distribution


def test_missing_optional_source_classified_as_partial_not_invalid():
    content = (
        "[ERROR] 2026-12-18 15:31:00 - Authentication failed\n"
        "2026-12-18T15:32:00Z | WARN | Slow response\n"
        "2026-12-18 15:33:00 [INFO] [] Background job started\n"
        "2026-12-18 15:34:00 ERROR - Gateway timeout\n"
    )
    result = parse_log_file(filename="missing_sources.txt", content=content)

    assert result["total_records"] == 4
    assert result["successfully_parsed_records"] == 4
    assert result["complete_records"] == 0
    assert result["partially_parsed_records"] == 4
    assert result["invalid_records"] == 0
    assert result["parsing_errors"] == []
    assert all(rec["source"] is None for rec in result["valid_records"])
    assert sum(result["pattern_distribution"].values()) == 4
