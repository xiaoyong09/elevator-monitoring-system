import py_compile


def test_models_compile():
    py_compile.compile("backend/models/elevator.py", doraise=True)
    py_compile.compile("backend/models/alarm.py", doraise=True)

