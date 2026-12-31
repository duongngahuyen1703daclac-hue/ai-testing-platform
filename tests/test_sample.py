def test_addition():
    assert 1 + 1 == 2


def test_string():
    assert "AI Testing".lower() == "ai testing"


def test_login_success():
    username = "qa_user"
    password = "123456"

    assert username == "qa_user"
    assert password == "123456"


def test_login_failed():
    username = "wrong_user"

    assert username != "qa_user"

def test_print():
    print("For check only.......")
    print("\nTest case 3: Developer push new commit.")

def test_intentional_failure():
    assert 1 == 2