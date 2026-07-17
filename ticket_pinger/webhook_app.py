"""Lightweight response-collection endpoint for Adaptive Card button clicks.

This is the "Azure Function or lightweight webhook endpoint you control"
from the Project 3 spec. It's written as a small Flask app so it runs
locally with `flask run` / any WSGI host; the request-handling logic itself
(`handle_response_payload`) is a pure function of (payload, conn, secret) so
it's unit-testable without spinning up a server, and can be dropped
unchanged into an Azure Functions HTTP trigger (`func.HttpRequest.get_json()`
-> handle_response_payload -> `func.HttpResponse(...)`) if/when this moves to
Path B infra.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from typing import Any

from flask import Flask, g, jsonify, request

from ticket_pinger import store
from ticket_pinger.cards import RESPONSE_OPTIONS
from ticket_pinger.config import Config
from ticket_pinger.signing import verify_ping

VALID_RESPONSES = {value for value, _label in RESPONSE_OPTIONS}


def handle_response_payload(
    payload: dict[str, Any], conn: sqlite3.Connection, secret: str
) -> tuple[int, dict]:
    """Validate + record a single Adaptive Card response submission.

    Returns (http_status, response_body). Kept free of Flask so it's testable
    directly and portable to other HTTP hosting (Azure Functions, etc).
    """
    ping_id = payload.get("ping_id")
    ticket_key = payload.get("ticket_key")
    response = payload.get("response")
    token = payload.get("token")

    if not ping_id or not ticket_key or not response or not token:
        return 400, {"error": "ping_id, ticket_key, response, and token are all required"}

    if response not in VALID_RESPONSES:
        return 400, {"error": f"response must be one of {sorted(VALID_RESPONSES)}"}

    if not verify_ping(ping_id, token, secret):
        return 401, {"error": "invalid or expired token"}

    ping = store.get_ping(conn, ping_id)
    if ping is None:
        return 404, {"error": "unknown ping_id"}
    if ping.ticket_key != ticket_key:
        # The token only binds to ping_id; this extra check catches a client
        # sending a mismatched ticket_key for an otherwise-valid token.
        return 422, {"error": "ticket_key does not match this ping"}

    store.record_response(conn, ping_id, ticket_key, response, datetime.now(timezone.utc))
    return 200, {"status": "recorded", "ticket_key": ticket_key, "response": response}


def create_app(config: Config | None = None) -> Flask:
    config = config or Config.from_env()
    # Ensure the schema exists up front, but don't hold this connection open
    # across requests -- the dev/production WSGI server may dispatch requests
    # on different threads, and sqlite3 connections aren't thread-safe.
    store.init_db(config.db_path).close()
    app = Flask(__name__)

    def get_conn() -> Any:
        if "db" not in g:
            g.db = store.init_db(config.db_path)
        return g.db

    @app.teardown_appcontext
    def close_conn(exception=None):
        conn = g.pop("db", None)
        if conn is not None:
            conn.close()

    @app.get("/healthz")
    def healthz():
        return jsonify({"status": "ok"})

    @app.post("/respond")
    def respond():
        payload = request.get_json(silent=True) or {}
        status, body = handle_response_payload(payload, get_conn(), config.signing_secret)
        return jsonify(body), status

    return app


if __name__ == "__main__":
    create_app().run(port=8000)
