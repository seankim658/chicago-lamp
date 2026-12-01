from lamp_schemas import TimeMethod


def test_time_methods_are_named_as_event_files_write_them() -> None:
    assert [method.value for method in TimeMethod] == ["observed", "interpolated", "poll_change"]
