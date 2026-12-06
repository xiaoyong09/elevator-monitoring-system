import py_compile


def test_services_compile():
    py_compile.compile("backend/services/database.py", doraise=True)
    py_compile.compile("backend/services/alarm_service.py", doraise=True)
    py_compile.compile("backend/core/motion_detector.py", doraise=True)

