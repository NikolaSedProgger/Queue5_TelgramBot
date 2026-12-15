import os, sys, json, hmac, hashlib, urllib.parse, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "api"))
os.environ.setdefault("BOT_TOKEN", "123456:test_token")
os.environ.setdefault("BOT_USERNAME", "example_bot")
os.environ.setdefault("MINI_APP_SHORT_NAME", "queue")
os.environ.setdefault("DATABASE_URL", "postgresql://test:test@localhost/test")
from index import parse_duration, parse_queue_args, validate_init_data

def signed_init_data(data):
    token = os.environ["BOT_TOKEN"]
    check = "\n".join(f"{k}={v}" for k,v in sorted(data.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    data = dict(data)
    data["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urllib.parse.urlencode(data)

def test_duration_formats():
    assert parse_duration("30s") == 30
    assert parse_duration("5m") == 300
    assert parse_duration("2h") == 7200
    assert parse_duration("5") is None

def test_single_queue_defaults():
    assert parse_queue_args(' "Анализ данных" ') == (["Анализ данных"], 300, 0)
    assert parse_queue_args(' "Физика" 30s ') == (["Физика"], 30, 0)

def test_multi_queue_defaults_and_flags():
    assert parse_queue_args(' "Математика" "Физика" ', True) == (["Математика","Физика"],300,0)
    assert parse_queue_args(' "Математика" "Физика" 10m 1 ', True) == (["Математика","Физика"],600,1)
    assert parse_queue_args(' "Математика" 1 ', True) == (["Математика"],300,1)

def test_init_data_valid_signature():
    data = {"auth_date":str(int(time.time())), "query_id":"q",
            "user":json.dumps({"id":123,"first_name":"Test"})}
    assert validate_init_data(signed_init_data(data)) is not None

def test_init_data_rejects_tampering():
    data = {"auth_date":str(int(time.time())), "query_id":"q",
            "user":json.dumps({"id":123,"first_name":"Test"})}
    signed = signed_init_data(data) + "&user=forged"
    assert validate_init_data(signed) is None
