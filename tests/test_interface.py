def test_public_pages_follow_the_supported_design(client):
    home = client.get("/")
    login = client.get("/login")
    register = client.get("/register")
    assert home.status_code == login.status_code == register.status_code == 200
    assert b"Get the support you need, in one place" in home.data
    assert b"Student Support Case Management System" in home.data
    assert b"Student Support Made Simple" in login.data
    assert b"<h1>Sign in</h1>" in login.data
    assert b"Forgot password" not in login.data
    assert b"Remember me" not in login.data
    assert b"student account" in register.data.lower()
    assert b"uppercase" in register.data
    assert b'name="student_id"' not in register.data
    assert b"images/student-support.svg" in home.data
    stylesheet = client.get("/static/style.css")
    assert stylesheet.status_code == 200
    assert b"images/auth-campus.jpg" in stylesheet.data
    assert b"unsafe-inline" not in stylesheet.data
