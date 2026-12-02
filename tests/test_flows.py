import io
import threading

import pytest
from PIL import Image

from studio_rb import create_app, create_user
from studio_rb.utils import today_sp

EMAIL, PW = "dona@studiorb.com", "Senha1234"


@pytest.fixture()
def app(tmp_path):
    app = create_app({"DATABASE": str(tmp_path / "t.db"), "TESTING": True, "SECRET_KEY": "x"})
    create_user(app.config, "Rita", EMAIL, PW)
    return app


class Client:
    def __init__(self, app):
        self.c = app.test_client()
        self.csrf = ""

    def _token(self):
        r = self.c.get("/login")
        import re
        self.csrf = re.search(r'name="csrf-token" content="([^"]+)"', r.get_data(as_text=True)).group(1)

    def login(self, email=EMAIL, pw=PW):
        self._token()
        r = self.req("post", "/api/login", {"email": email, "password": pw, "remember": True})
        if r.status_code == 200:
            self.csrf = r.get_json()["csrf"]
        return r

    def req(self, method, url, body=None, **kw):
        h = {"X-CSRF-Token": self.csrf}
        if isinstance(body, dict) and not kw.get("data"):
            return getattr(self.c, method)(url, json=body, headers=h)
        return getattr(self.c, method)(url, headers=h, **kw)

    def get(self, url): return self.req("get", url)
    def post(self, url, body=None, **kw): return self.req("post", url, body or {}, **kw)
    def put(self, url, body=None, **kw): return self.req("put", url, body or {}, **kw)
    def delete(self, url): return self.req("delete", url)


@pytest.fixture()
def cl(app):
    c = Client(app)
    assert c.login().status_code == 200
    return c


def mk_proc(cl, name="Volume Brasileiro", price=11000, **kw):
    body = {"name": name, "price_cents": price, "duration_min": 120, "maintenance_price_cents": 9000,
            "maintenance_duration_min": 90, "description": "x", "active": "1", **kw}
    r = cl.post("/api/procedures", data=body, content_type="multipart/form-data")
    assert r.status_code == 201, r.get_json()
    return r.get_json()["item"]


def mk_appt(cl, proc, name="Ana", phone="11999990000", date=None, time="10:00", **kw):
    body = {"client_name": name, "phone": phone, "procedure_id": proc["id"], "date": date or today_sp().isoformat(),
            "time": time, **kw}
    r = cl.post("/api/appointments", body)
    assert r.status_code == 201, r.get_json()
    return r.get_json()["item"]


def month():
    return today_sp().isoformat()[:7]


# ---------- segurança / login ----------
def test_pages_and_api_require_login(app):
    c = Client(app)
    assert c.c.get("/").status_code == 302 and "/login" in c.c.get("/").headers["Location"]
    for url in ("/api/dashboard", "/api/procedures", "/api/clients", "/api/appointments", "/api/finance", "/api/settings"):
        assert c.c.get(url).status_code == 401
    assert c.c.get("/media/" + "a" * 32 + ".jpg").status_code == 401


def test_login_wrong_password_and_rate_limit(app):
    c = Client(app)
    assert c.login(pw="errada123").status_code == 401
    for _ in range(5):
        c.req("post", "/api/login", {"email": EMAIL, "password": "errada123"})
    r = c.req("post", "/api/login", {"email": EMAIL, "password": PW})
    assert r.status_code == 429


def test_csrf_required(cl):
    cl.csrf = "forjado"
    assert cl.post("/api/clients", {"name": "X", "phone": "11999990000"}).status_code == 403


def test_logout_and_session_persist(app):
    c = Client(app)
    c.login()
    assert c.get("/api/dashboard").status_code == 200
    c.post("/api/logout")
    assert c.get("/api/dashboard").status_code == 401


def test_password_reset_flow(app, tmp_path):
    c = Client(app)
    c._token()
    assert c.post("/api/password/forgot", {"email": EMAIL}).status_code == 200
    assert c.post("/api/password/forgot", {"email": "naoexiste@x.com"}).status_code == 200  # resposta idêntica
    link = (tmp_path / "reset_links.log").read_text().split()[-1]
    token = link.split("token=")[1]
    assert c.post("/api/password/reset", {"token": token, "password": "curta"}).status_code == 400
    assert c.post("/api/password/reset", {"token": token, "password": "NovaSenha99"}).status_code == 200
    c._token()  # a sessão é limpa após redefinir; a página de login entrega novo token
    assert c.post("/api/password/reset", {"token": token, "password": "OutraSenha99"}).status_code == 400  # uso único
    assert c.login(pw=PW).status_code == 401
    assert c.login(pw="NovaSenha99").status_code == 200


def test_change_password_invalidates_other_sessions(app, cl):
    other = Client(app); other.login()
    assert cl.post("/api/account/password", {"current": PW, "password": "Trocada123"}).status_code == 200
    assert cl.get("/api/dashboard").status_code == 200
    assert other.get("/api/dashboard").status_code == 401


# ---------- procedimentos ----------
def test_procedure_crud_and_validation(cl):
    p = mk_proc(cl)
    assert p["price_cents"] == 11000 and p["active"]
    assert cl.post("/api/procedures", data={"name": "", "price_cents": 1, "duration_min": 1},
                   content_type="multipart/form-data").status_code == 400
    assert cl.post("/api/procedures", data={"name": "volume brasileiro", "price_cents": 1, "duration_min": 10},
                   content_type="multipart/form-data").status_code == 409
    r = cl.put(f"/api/procedures/{p['id']}", data={"name": "Volume Brasileiro", "price_cents": 12000, "duration_min": 120,
               "maintenance_price_cents": 9000, "maintenance_duration_min": 90, "active": "1"},
               content_type="multipart/form-data")
    assert r.status_code == 200 and r.get_json()["item"]["price_cents"] == 12000
    assert cl.post(f"/api/procedures/{p['id']}/toggle", {"active": False}).status_code == 200
    assert cl.delete(f"/api/procedures/{p['id']}").get_json()["mode"] == "deleted"
    assert cl.get("/api/procedures").get_json()["items"] == []


def test_procedure_image_upload_and_reject_fake(cl):
    buf = io.BytesIO(); Image.new("RGB", (50, 40), "pink").save(buf, "PNG"); buf.seek(0)
    r = cl.post("/api/procedures", data={"name": "Com foto", "price_cents": 5000, "duration_min": 30,
                "image": (buf, "foto.png")}, content_type="multipart/form-data")
    assert r.status_code == 201
    url = r.get_json()["item"]["image_url"]
    assert url and cl.c.get(url).status_code == 200
    r = cl.post("/api/procedures", data={"name": "Falsa", "price_cents": 5000, "duration_min": 30,
                "image": (io.BytesIO(b"<script>alert(1)</script>"), "x.png")}, content_type="multipart/form-data")
    assert r.status_code == 400


def test_inactive_procedure_not_schedulable(cl):
    p = mk_proc(cl, active="0")
    r = cl.post("/api/appointments", {"client_name": "Ana", "phone": "11999990000", "procedure_id": p["id"],
                                      "date": today_sp().isoformat(), "time": "10:00"})
    assert r.status_code == 400


# ---------- clientes ----------
def test_client_create_dedupe_validation(cl):
    r = cl.post("/api/clients", {"name": "Bia", "phone": "(11) 98888-7777", "email": "bia@x.com"})
    assert r.status_code == 201 and r.get_json()["item"]["phone"] == "11988887777"
    assert cl.post("/api/clients", {"name": "Bia", "phone": "11988887777"}).status_code == 409
    assert cl.post("/api/clients", {"name": "Z", "phone": "123"}).status_code == 400
    assert cl.post("/api/clients", {"name": "Z", "phone": "11988887777", "email": "ruim"}).status_code == 400
    assert len(cl.get("/api/clients?q=9888").get_json()["items"]) == 1


# ---------- agendamentos ----------
def test_create_appointment_autoprice_override_and_client_reuse(cl):
    p = mk_proc(cl)
    a = mk_appt(cl, p)
    assert a["price_cents"] == 11000 and a["status"] == "pending" and a["duration_min"] == 120
    b = mk_appt(cl, p, time="14:00", price_cents=9990)
    assert b["price_cents"] == 9990 and b["client_id"] == a["client_id"]  # mesma cliente reaproveitada
    m = mk_appt(cl, p, name="Carla", phone="11977776666", time="17:00", kind="maintenance")
    assert m["price_cents"] == 9000 and m["duration_min"] == 90
    assert len(cl.get("/api/clients").get_json()["items"]) == 2


def test_appointment_validation_and_time_conflict(cl):
    p = mk_proc(cl)
    base = {"client_name": "Ana", "phone": "11999990000", "procedure_id": p["id"], "date": today_sp().isoformat(), "time": "10:00"}
    assert cl.post("/api/appointments", {**base, "client_name": ""}).status_code == 400
    assert cl.post("/api/appointments", {**base, "time": "25:00"}).status_code == 400
    assert cl.post("/api/appointments", {**base, "date": "31/12/2026"}).status_code == 400
    assert cl.post("/api/appointments", {**base, "phone": "1"}).status_code == 400
    assert cl.post("/api/appointments", {**base, "procedure_id": 9999}).status_code == 404
    assert cl.post("/api/appointments", base).status_code == 201
    r = cl.post("/api/appointments", {**base, "client_name": "Outra", "phone": "11955554444", "time": "11:00"})
    assert r.status_code == 409 and r.get_json()["code"] == "warning"
    assert cl.post("/api/appointments", {**base, "client_name": "Outra", "phone": "11955554444", "time": "11:00", "force": True}).status_code == 201


def test_cancel_keeps_history_and_no_revenue(cl):
    p = mk_proc(cl)
    a = mk_appt(cl, p)
    assert cl.post(f"/api/appointments/{a['id']}/cancel", {"reason": "desistiu"}).status_code == 200
    assert cl.post(f"/api/appointments/{a['id']}/complete", {}).status_code == 409  # cancelado não conclui
    f = cl.get(f"/api/finance?mode=monthly&ref={month()}").get_json()
    assert f["total_cents"] == 0 and f["count"] == 0
    assert cl.get("/api/appointments?status=cancelled").get_json()["total"] == 1
    assert cl.get("/api/dashboard").get_json()["total"] == 1
    assert cl.post(f"/api/appointments/{a['id']}/reopen").status_code == 200


def test_only_completed_counts_in_finance(cl):
    p = mk_proc(cl)
    a = mk_appt(cl, p, time="08:00"); b = mk_appt(cl, p, name="B", phone="11911112222", time="12:00")
    c = mk_appt(cl, p, name="C", phone="11933334444", time="16:00")
    cl.post(f"/api/appointments/{b['id']}/confirm")
    # pendente e confirmado: nada de faturamento
    assert cl.get(f"/api/finance?ref={month()}").get_json()["total_cents"] == 0
    r = cl.post(f"/api/appointments/{a['id']}/complete", {"received_cents": 10000})
    assert r.status_code == 200 and r.get_json()["item"]["received_cents"] == 10000
    f = cl.get(f"/api/finance?ref={month()}").get_json()
    assert f["total_cents"] == 10000 and f["count"] == 1 and f["clients"] == 1 and f["average_cents"] == 10000
    d = cl.get("/api/dashboard").get_json()
    assert (d["pending"], d["confirmed"], d["completed"], d["total"]) == (1, 1, 1, 3)


def test_complete_twice_not_double_counted(cl):
    p = mk_proc(cl)
    a = mk_appt(cl, p)
    assert cl.post(f"/api/appointments/{a['id']}/complete", {}).status_code == 200
    r = cl.post(f"/api/appointments/{a['id']}/complete", {"received_cents": 99999})
    assert r.status_code == 409
    f = cl.get(f"/api/finance?ref={month()}").get_json()
    assert f["total_cents"] == 11000 and f["count"] == 1
    assert cl.put(f"/api/appointments/{a['id']}", {"client_name": "Ana", "phone": "11999990000", "procedure_id": p["id"],
                  "date": today_sp().isoformat(), "time": "10:00"}).status_code == 409  # concluído não edita


def test_concurrent_completion_counts_once(app, cl):
    p = mk_proc(cl)
    a = mk_appt(cl, p)
    results = []

    def go():
        c = Client(app); c.login()
        results.append(c.post(f"/api/appointments/{a['id']}/complete", {}).status_code)
    ts = [threading.Thread(target=go) for _ in range(5)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert sorted(results).count(200) == 1
    assert cl.get(f"/api/finance?ref={month()}").get_json()["count"] == 1


def test_price_change_does_not_alter_old_appointments(cl):
    p = mk_proc(cl)
    old = mk_appt(cl, p, time="08:00")
    cl.post(f"/api/appointments/{old['id']}/complete", {})
    cl.put(f"/api/procedures/{p['id']}", data={"name": "Volume Russo", "price_cents": 20000, "duration_min": 120,
           "active": "1"}, content_type="multipart/form-data")
    new = mk_appt(cl, p, name="N", phone="11922223333", time="12:00")
    assert new["price_cents"] == 20000
    got = cl.get(f"/api/appointments/{old['id']}").get_json()["item"]
    assert got["price_cents"] == 11000 and got["received_cents"] == 11000 and got["procedure_name"] == "Volume Brasileiro"
    f = cl.get(f"/api/finance?ref={month()}").get_json()
    assert f["total_cents"] == 11000 and f["services"][0]["name"] == "Volume Brasileiro"  # nome vigente no atendimento antigo


def test_delete_procedure_with_history_preserves_completed(cl):
    p = mk_proc(cl)
    a = mk_appt(cl, p)
    cl.post(f"/api/appointments/{a['id']}/complete", {})
    assert cl.delete(f"/api/procedures/{p['id']}").get_json()["mode"] == "archived"
    assert cl.get("/api/procedures").get_json()["items"] == []
    f = cl.get(f"/api/finance?ref={month()}").get_json()
    assert f["total_cents"] == 11000 and f["items"][0]["procedure_name"] == "Volume Brasileiro"
    assert cl.delete(f"/api/clients/{a['client_id']}").status_code == 409  # cliente com histórico


# ---------- financeiro: períodos pela data de conclusão ----------
def test_finance_filters_by_completion_date(cl):
    p = mk_proc(cl)
    seeds = [("2026-01-15", 10000), ("2026-03-31", 20000), ("2026-04-01", 40000), ("2026-12-02", 80000), ("2025-12-31", 1000)]
    for i, (d, val) in enumerate(seeds):
        # agendado em outra data (futura) para provar que vale a data de conclusão
        a = mk_appt(cl, p, name=f"C{i}", phone=f"1190000000{i}", date=f"2027-05-{10 + i}", time="10:00")
        r = cl.post(f"/api/appointments/{a['id']}/complete", {"received_cents": val, "completed_date": d})
        assert r.status_code == 200, r.get_json()
    q = lambda mode, ref, extra="": cl.get(f"/api/finance?mode={mode}&ref={ref}{extra}").get_json()
    assert q("monthly", "2026-12")["total_cents"] == 80000
    assert q("monthly", "2026-03")["total_cents"] == 20000
    t1 = q("quarterly", "2026-02")
    assert t1["total_cents"] == 30000 and t1["count"] == 2 and t1["label"].startswith("1º trimestre")
    assert q("quarterly", "2026-05")["total_cents"] == 40000
    y = q("annual", "2026-06")
    assert y["total_cents"] == 150000 and y["count"] == 4 and y["clients"] == 4 and y["average_cents"] == 37500
    assert len(y["chart"]) == 12
    assert q("annual", "2025-01")["total_cents"] == 1000
    s = y["services"][0]
    assert s["count"] == 4 and s["share"] == 100.0
    assert q("monthly", "2026-12", f"&procedure_id={p['id'] + 99}")["total_cents"] == 0
    assert cl.get("/api/finance?mode=weekly&ref=2026-01").status_code == 400
    assert cl.get("/api/finance?mode=monthly&ref=abc").status_code == 400


def test_completion_date_future_rejected(cl):
    p = mk_proc(cl); a = mk_appt(cl, p)
    assert cl.post(f"/api/appointments/{a['id']}/complete", {"completed_date": "2999-01-01"}).status_code == 400


def test_persistence_across_app_restart(tmp_path):
    db = str(tmp_path / "p.db")
    app1 = create_app({"DATABASE": db, "SECRET_KEY": "x"})
    create_user(app1.config, "Rita", EMAIL, PW)
    c1 = Client(app1); c1.login()
    p = mk_proc(c1); a = mk_appt(c1, p)
    c1.post(f"/api/appointments/{a['id']}/complete", {})
    app2 = create_app({"DATABASE": db, "SECRET_KEY": "x"})  # "reinicia o servidor"
    c2 = Client(app2); assert c2.login().status_code == 200
    assert c2.get(f"/api/finance?ref={month()}").get_json()["total_cents"] == 11000
    assert len(c2.get("/api/procedures").get_json()["items"]) == 1


def test_db_constraints_block_inconsistent_completion(app):
    import sqlite3
    con = sqlite3.connect(app.config["DATABASE"])
    con.execute("INSERT INTO clients(name,phone,created_at,updated_at) VALUES('a','11999990000','x','x')")
    con.execute("INSERT INTO procedures(name,price_cents,duration_min,created_at,updated_at) VALUES('p',1,1,'x','x')")
    with pytest.raises(sqlite3.IntegrityError):  # concluído sem valor/data não é aceito pelo banco
        con.execute("INSERT INTO appointments(client_id,procedure_id,procedure_name,scheduled_date,scheduled_time,duration_min,"
                    "price_cents,status,created_at,updated_at) VALUES(1,1,'p','2026-01-01','10:00',1,1,'completed','x','x')")


def test_audit_history_recorded(cl):
    p = mk_proc(cl); a = mk_appt(cl, p)
    cl.post(f"/api/appointments/{a['id']}/confirm"); cl.post(f"/api/appointments/{a['id']}/complete", {})
    h = cl.get(f"/api/appointments/{a['id']}").get_json()["history"]
    assert [x["action"] for x in h] == ["created", "confirmed", "completed"]


# ---------- camada PostgreSQL (sem precisar de servidor) ----------
def test_pg_translation_and_row():
    from studio_rb.db import Row, to_pg
    assert to_pg("SELECT * FROM t WHERE a = ? AND b LIKE ?") == "SELECT * FROM t WHERE a = %s AND b LIKE %s"
    assert to_pg("INSERT INTO clients(name) VALUES (?)").endswith("VALUES (%s) RETURNING id")
    assert "RETURNING" not in to_pg("INSERT INTO settings(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value")
    assert "RETURNING" not in to_pg("INSERT INTO uploaded_files(name, mime, data, created_at) VALUES (?,?,?,?)")
    assert to_pg("SELECT 1 WHERE x LIKE '5%'") == "SELECT 1 WHERE x LIKE '5%%'"
    r = Row([("n", 7), ("name", "Ana")])
    assert r[0] == 7 and r["name"] == "Ana" and dict(r) == {"n": 7, "name": "Ana"} and "n" in r.keys()


def test_pg_conn_returns_lastrowid_and_rowcount():
    from studio_rb.db import Conn, Row

    class FakeCur:
        def __init__(self, desc, row, rc): self.description, self._row, self.rowcount = desc, row, rc
        def fetchone(self): return self._row
        def fetchall(self): return [self._row]

    class FakeRaw:
        def execute(self, sql, params):
            if sql.startswith("INSERT"): return FakeCur([object()], Row([("id", 42)]), 1)
            return FakeCur(None, None, 3)

    c = Conn(FakeRaw(), "pg")
    assert c.execute("INSERT INTO clients(name) VALUES (?)", ("x",)).lastrowid == 42
    assert c.execute("UPDATE clients SET name = ?", ("y",)).rowcount == 3
