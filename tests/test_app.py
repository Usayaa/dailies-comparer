"""End-to-end tests of the web pages using Flask's test client."""

import pytest

from app import create_app
from app.models import User, db

WORDLE = "Wordle 1,621 4/6\n\n⬛🟨⬛⬛⬛\n🟩🟩🟩🟩🟩"


@pytest.fixture
def app(tmp_path):
    app = create_app(
        {
            "TESTING": True,
            "WTF_CSRF_ENABLED": False,
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'test.sqlite'}",
        }
    )
    with app.app_context():
        db.create_all()
        for name, admin in [("anna", True), ("ben", False)]:
            user = User(username=name, is_admin=admin, language="en")
            user.set_password("password123")
            db.session.add(user)
        db.session.commit()
    return app


def client_for(app, username):
    client = app.test_client()
    client.post("/login", data={"username": username, "password": "password123"})
    return client


def test_login_required(app):
    response = app.test_client().get("/")
    assert response.status_code == 302 and "/login" in response.location


def test_wrong_password(app):
    response = app.test_client().post(
        "/login", data={"username": "anna", "password": "nope"}, follow_redirects=True
    )
    assert "Benutzername oder Passwort falsch".encode() in response.data  # German by default


def test_submit_and_duplicate(app):
    anna = client_for(app, "anna")
    response = anna.post("/submit", data={"text": WORDLE}, follow_redirects=True)
    assert b"Saved Wordle #1621: 4/6" in response.data
    response = anna.post("/submit", data={"text": WORDLE}, follow_redirects=True)
    assert b"already submitted" in response.data


def test_unknown_text(app):
    response = client_for(app, "anna").post("/submit", data={"text": "hi"})
    assert b"couldn&#39;t match" in response.data


def test_no_spoilers_until_played(app):
    client_for(app, "anna").post("/submit", data={"text": WORDLE})
    ben = client_for(app, "ben")
    page = ben.get("/game/wordle/1621").data
    assert b"4/6" not in page and b"Play this puzzle first" in page
    # Ben plays it too, now he can see Anna's result.
    ben.post("/submit", data={"text": "Wordle 1,621 X/6\n\n⬛⬛⬛⬛⬛"})
    assert b"4/6" in ben.get("/game/wordle/1621").data


def test_spoiler_toggle_off(app):
    client_for(app, "anna").post("/submit", data={"text": WORDLE})
    ben = client_for(app, "ben")
    ben.post("/settings", data={"form": "preferences", "language": "en"})  # checkbox unticked
    assert b"4/6" in ben.get("/").data


def test_admin_only(app):
    assert client_for(app, "ben").get("/admin/").status_code == 403
    anna = client_for(app, "anna")
    response = anna.post("/admin/", data={"username": "carla"}, follow_redirects=True)
    assert b"User carla created" in response.data


def test_cannot_delete_others_result(app):
    client_for(app, "ben").post("/submit", data={"text": WORDLE})
    with app.app_context():
        from app.models import Result

        result_id = Result.query.one().id
    # anna is admin, so create a non-admin third user to try it
    anna = client_for(app, "anna")
    anna.post("/admin/", data={"username": "carla", "password": "password123"})
    carla = client_for(app, "carla")
    assert carla.post(f"/result/{result_id}/delete").status_code == 403


def test_stats_page(app):
    anna = client_for(app, "anna")
    anna.post("/submit", data={"text": WORDLE})
    anna.post("/submit", data={"text": "Wordle 1,622 3/6\n\n🟩🟩🟩🟩🟩"})
    page = anna.get("/stats").data
    assert b"3.5" in page  # average


def test_german_is_default(app):
    with app.app_context():
        user = User(username="dora", language="de")
        user.set_password("password123")
        db.session.add(user)
        db.session.commit()
    assert b"Statistiken" in client_for(app, "dora").get("/").data


def test_krillion_stats_higher_is_better(app):
    anna = client_for(app, "anna")
    anna.post("/submit", data={"text": "Krillion #134 🦐\n330\n\n🏮🐟🦑🐟🫧🏮🐟"})
    anna.post("/submit", data={"text": "Krillion #135 🦐\n510\n\n🏮🐟🦑🐟🫧🏮🐟"})
    with app.app_context():
        from app.games import GAMES
        from app.main import game_stats, stats_entries
        from app.models import Result

        game = GAMES["krillion"]
        stats = game_stats(game, stats_entries(game, Result.query.all(), None), 135)
    assert stats["best"] == 510
    assert stats["average"] == 420
    assert stats["distribution"] == [("500+", 1), ("300+", 1)]


def test_travle_failed_summary(app):
    anna = client_for(app, "anna")
    response = anna.post(
        "/submit", data={"text": "#travle #84 (3 away)\n🟥🟥🟥🟥🟥🟥🟥\nhttps://travle.earth"},
        follow_redirects=True,
    )
    assert "Saved Travle #84: ✗ (3 away)".encode() in response.data


LOLDLE = """I've completed all the modes of #LoLdle #1604 today:
❓ Classic: 7
💬 Quote: 1
🔥 Ability: 3 🧠 ✓
😀 Emoji: 2
🎨 Splash: 2 ✓

https://loldle.net"""


def test_loldle_stats_per_mode(app):
    anna = client_for(app, "anna")
    response = anna.post("/submit", data={"text": LOLDLE}, follow_redirects=True)
    assert "Saved LoLdle #1604: ❓7\n💬1\n🔥3\n😀2\n🎨2".encode() in response.data
    page = anna.get("/stats").data.decode()
    for title in ["❓ Classic", "💬 Quote", "🔥 Ability", "😀 Emoji", "🎨 Splash"]:
        assert f"LoLdle {title}" in page


# --- Playing together -------------------------------------------------------


def add_user(app, name):
    with app.app_context():
        user = User(username=name, language="en")
        user.set_password("password123")
        db.session.add(user)
        db.session.commit()
        return user.id


def user_id(app, name):
    with app.app_context():
        return User.query.filter_by(username=name).one().id


def test_submit_together(app):
    ben_id = user_id(app, "ben")
    anna = client_for(app, "anna")
    response = anna.post("/submit", data={"text": WORDLE, "together": [ben_id]}, follow_redirects=True)
    assert b"Also saved for ben" in response.data
    assert "🤝 together with ben".encode() in response.data
    # Ben has the result too, so the puzzle isn't hidden from him any more.
    ben_page = client_for(app, "ben").get("/").data.decode()
    assert "🤝 4/6" in ben_page
    with app.app_context():
        from app.models import Result

        results = Result.query.all()
        assert len(results) == 2 and results[0].team_id == results[1].team_id is not None


def test_partner_with_own_result_is_skipped(app):
    ben_id, carla_id = user_id(app, "ben"), add_user(app, "carla")
    client_for(app, "ben").post("/submit", data={"text": "Wordle 1,621 2/6\n\n🟩🟩🟩🟩🟩"})
    response = client_for(app, "anna").post(
        "/submit", data={"text": WORDLE, "together": [ben_id, carla_id]}, follow_redirects=True
    )
    assert b"Also saved for carla" in response.data
    assert b"Not saved for ben" in response.data
    with app.app_context():
        from app.models import Result

        ben = Result.query.filter_by(user_id=ben_id).one()
        assert (ben.score, ben.team_id) == (2, None)  # Ben's own result is untouched


def test_deleting_own_copy_keeps_partner_result(app):
    ben_id = user_id(app, "ben")
    client_for(app, "anna").post("/submit", data={"text": WORDLE, "together": [ben_id]})
    with app.app_context():
        from app.models import Result

        ben_result_id = Result.query.filter_by(user_id=ben_id).one().id
    client_for(app, "ben").post(f"/result/{ben_result_id}/delete")
    with app.app_context():
        from app.models import Result

        remaining = Result.query.one()
        assert remaining.user.username == "anna"
        assert remaining.team_id is None  # no partner left, so it's a solo result again


def test_existing_database_gets_team_column(tmp_path):
    """A database created before the team feature is upgraded on startup."""
    import sqlite3

    path = tmp_path / "old.sqlite"
    connection = sqlite3.connect(path)
    connection.executescript(
        """
        CREATE TABLE user (id INTEGER PRIMARY KEY, username VARCHAR(40) UNIQUE NOT NULL,
            password_hash VARCHAR(255) NOT NULL, is_admin BOOLEAN NOT NULL,
            language VARCHAR(2) NOT NULL, hide_spoilers BOOLEAN NOT NULL);
        CREATE TABLE result (id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL,
            game_slug VARCHAR(30) NOT NULL, puzzle INTEGER NOT NULL, solved BOOLEAN NOT NULL,
            score INTEGER, details JSON NOT NULL, raw_text TEXT NOT NULL,
            submitted_at DATETIME NOT NULL);
        """
    )
    connection.close()
    create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": f"sqlite:///{path}"})
    columns = [row[1] for row in sqlite3.connect(path).execute("PRAGMA table_info(result)")]
    assert "team_id" in columns


def test_upgrade_tolerates_column_added_concurrently(tmp_path, monkeypatch):
    """Two Gunicorn workers may both try to add the column at the same time."""
    from sqlalchemy import inspect as real_inspect

    import app as app_module

    path = tmp_path / "db.sqlite"
    flask_app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": f"sqlite:///{path}"})

    class StaleInspector:
        """Pretends team_id is still missing, like a worker that checked too early."""

        def __init__(self, engine):
            self.real = real_inspect(engine)

        def get_columns(self, table):
            return [c for c in self.real.get_columns(table) if c["name"] != "team_id"]

    monkeypatch.setattr(app_module, "inspect", StaleInspector)
    with flask_app.app_context():
        app_module.upgrade_database()  # must not raise "duplicate column name"
