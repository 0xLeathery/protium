"""Explicit compatibility imports and read-only queries. Never used during launch."""
# SPDX-License-Identifier: GPL-3.0-or-later
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat

PROFILE_VERSION = 1
DB_VERSION = 2
STAGES = ("install", "launch", "gameplay", "exit", "relaunch")
VERIFICATIONS = ("observed", "reproduced", "independently confirmed")
CONFIDENCE = ("high", "medium", "unknown")
FEATURES = ("sse2", "sse4.1", "sse4.2", "avx", "avx2")
VALUES = {
    "engines": ("Unity", "Godot", "Unreal", "Source"),
    "graphics": ("d3d9", "d3d10", "d3d11", "d3d12", "opengl", "vulkan"),
    "dependencies": (".NET", ".NET Framework", "Visual C++ v14", "Visual C++ 2013",
                     "DirectX legacy runtime", "Steamworks"),
}
VERSION = r"[0-9]+(?:\.[0-9]+){0,3}(?:-(?:beta|rc)\.[0-9]+)?"
NUMBER = r"[1-9][0-9]{0,19}"


def require(condition):
    if not condition:
        raise ValueError("invalid evidence")


def field(value, pattern):
    require(isinstance(value, str) and len(value) <= 64 and re.fullmatch(pattern, value))
    return value


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(encode(value).encode()).hexdigest()


def finding(item, allowed):
    require(isinstance(item, dict) and item["value"] in allowed and item["confidence"] in CONFIDENCE)
    # Project only recognized kinds of evidence, never arbitrary strings.
    evidence = item["evidence"]
    if evidence in ("UnityPlayer.dll", "Windows shipping executable suffix", "matching .pck",
                    "engine.dll and Source support library", "PE CLR directory", "matching .runtimeconfig.json",
                    "PE machine and format", "no conclusive evidence", "x86-64 baseline",
                    "system_requirements.txt minimum CPU features", "system-requirements.txt minimum CPU features"):
        kind = evidence
    else:
        match = re.fullmatch(r"(executable|UnityPlayer\.dll) (direct|delayed) import of [a-z0-9_-]+\.dll", evidence)
        require(match)
        kind = " ".join(match.groups()) + " import"
    return dict(value=item["value"], confidence=item["confidence"], evidence=kind)


def fingerprint(data):
    if data is None:
        return None
    require(isinstance(data, dict) and set(data) == set(VALUES) | {"cpu"})
    out = {}
    for key, allowed in VALUES.items():
        require(isinstance(data[key], list) and len(data[key]) <= 128)
        out[key] = [finding(item, allowed) for item in data[key]]
    cpu = data["cpu"]
    require(set(cpu["requirements"]) == set(FEATURES))
    out["cpu"] = {
        "architecture": finding(cpu["architecture"], ("x86", "x86_64", "arm64", "unknown")),
        "requirements": {key: finding(cpu["requirements"][key], ("unknown", "required", "declared"))
                         for key in FEATURES},
    }
    return out


def project(record, checker):
    """Evaluate one #32 observation and discard notes, custom exports and raw identifiers."""
    require(isinstance(record, dict) and type(record["schema_version"]) is int
            and record["schema_version"] == PROFILE_VERSION)
    # Model identifiers contain a comma outside the offline report's text alphabet.
    mac = field(record["mac"], r"(?:Mac(?:BookPro|BookAir|mini|Pro|Studio)?[0-9]+[.,][0-9]+|Simulated Mac|unknown)")
    report = checker["evaluate"](dict(record, mac=mac.replace(",", ".")))
    app = field(report["game"], NUMBER)
    build = field(report["game_build"], NUMBER)
    version = field(report["protium"], VERSION)
    verification = record.get("verification", report["source"])
    require(verification in (("synthetic",) if report["source"] == "synthetic" else VERIFICATIONS))
    stamp = field(record["observed_at"], r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
    require(datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ") <= datetime.now(timezone.utc).replace(tzinfo=None))
    session = field(record["session_id"], r"[0-9a-f]{32}")
    runtime = record.get("runtime", {})
    require(isinstance(runtime, dict) and set(runtime) <= {"wine", "fex", "dxmt", "vkd3d-proton", "mesa"})
    runtime = {k: field(v, VERSION) for k, v in runtime.items()}
    environment = {
        "mac": mac,
        "processor": field(record.get("processor", "unknown"), r"(?:Apple M[0-9]+(?: Pro| Max| Ultra)?|unknown)"),
        "os": field(report["os"], VERSION + r"|Simulated OS|unknown"),
    }
    config = record.get("configuration", {})
    require(isinstance(config, dict) and set(config) <= {"opengl", "overlay", "fsync", "fexcache"})
    for key, value in config.items():
        require(value in (("new", "default") if key == "opengl" else ("on", "off", "default")))
    require(report["settings"] != "default" or all(v == "default" for v in config.values()))
    config = dict(config, baseline="default" if report["settings"] == "default" else "custom")
    diagnostics = {}
    for step, result in zip(record["steps"], report["stages"]):
        if "run" not in step:
            require("log_id" not in step)
            continue
        run = step["run"]
        # Never persist an explicitly overridden launch as a stock comparison.
        settings = run.get("settings")
        if config["baseline"] == "default" and isinstance(settings, dict):
            require(settings.get("env", []) == [])
        require(run.get("game_build", build) == build)
        require(run.get("session_id", session) == session)
        require(run.get("compat_preflight", False) == (run["end"] == "preflight")
                or (run.get("compat_preflight") and run["end"] == "ended"))
        label = result["diagnostic"]
        datetime.strptime(step["log_id"].split("@")[1], "%Y-%m-%d %H:%M:%S")
        identity = digest(step["log_id"])
        require(identity not in {d["identity"] for d in diagnostics.values()})
        diagnostics[step["stage"]] = dict(identity=identity, end=label["end"], signals=label["signals"],
                                          empty_env=label["empty_env"])
    failure = None
    if report["outcome"] == "fail":
        failure = dict(stage=report["stopped"], category=report["area"], signals=report["signals"],
                       confidence="unknown" if report["area"] == "Unknown" else "medium")
    return dict(schema_version=PROFILE_VERSION, app_id=app, game_build=build, protium_version=version,
                session_id=session, observed_at=stamp, verification=verification, source=report["source"],
                environment=environment, runtime=runtime, configuration=config,
                scenario_id=digest(report["scenario"]), fingerprint=fingerprint(record.get("fingerprint")),
                lifecycle={row["stage"]: row["status"] for row in report["stages"]},
                failure=failure, diagnostics=diagnostics)


# Each migration is a sequence of individual statements. executescript can implicitly commit.
SCHEMA = (
    "CREATE TABLE games(app TEXT PRIMARY KEY NOT NULL)",
    """CREATE TABLE builds(app TEXT REFERENCES games NOT NULL, build TEXT NOT NULL, PRIMARY KEY(app,build))""",
    """CREATE TABLE environments(id TEXT PRIMARY KEY NOT NULL, data TEXT NOT NULL)""",
    """CREATE TABLE sessions(id INTEGER PRIMARY KEY, source TEXT NOT NULL, session TEXT NOT NULL,
       app TEXT NOT NULL, build TEXT NOT NULL, env TEXT REFERENCES environments NOT NULL,
       observed TEXT NOT NULL, verification TEXT NOT NULL, scenario TEXT NOT NULL, checksum TEXT NOT NULL,
       FOREIGN KEY(app,build) REFERENCES builds, UNIQUE(source,session), UNIQUE(id,source))""",
    """CREATE TABLE fingerprints(id INTEGER PRIMARY KEY REFERENCES sessions, data TEXT NOT NULL)""",
    """CREATE TABLE lifecycle(id INTEGER NOT NULL REFERENCES sessions, stage TEXT NOT NULL,
       status TEXT NOT NULL, PRIMARY KEY(id,stage))""",
    """CREATE TABLE diagnostics(id INTEGER NOT NULL, source TEXT NOT NULL, stage TEXT NOT NULL,
       identity TEXT NOT NULL, data TEXT NOT NULL, FOREIGN KEY(id,source) REFERENCES sessions(id,source),
       FOREIGN KEY(id,stage) REFERENCES lifecycle, UNIQUE(source,identity), PRIMARY KEY(id,stage))""",
    """CREATE TABLE failures(id INTEGER PRIMARY KEY REFERENCES sessions, data TEXT NOT NULL)""",
)

HISTORY_INDEX = "CREATE INDEX history ON sessions(app,observed,id)"


def migrate(db, version, schema):
    if version == 0 and not schema:
        for statement in SCHEMA:
            db.execute(statement)
        version, schema = 1, set(SCHEMA)
    if version == 1:
        require(schema == set(SCHEMA))
        validate(db)
        db.execute(HISTORY_INDEX)
        db.execute("PRAGMA user_version=2")
    else:
        require(version == DB_VERSION and schema == set(SCHEMA) | {HISTORY_INDEX})


@contextmanager
def database(path, write=False):
    if write:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError
    uri = path.absolute().as_uri() + ("?mode=rwc" if write else "?mode=ro")
    with closing(sqlite3.connect(uri, uri=True, isolation_level=None, timeout=5)) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        schema = {row[0] for row in db.execute("SELECT sql FROM sqlite_master WHERE sql IS NOT NULL")}
        if write:
            migrate(db, version, schema)
        else:
            require(version == DB_VERSION and schema == set(SCHEMA) | {HISTORY_INDEX})
        yield db
        db.execute("COMMIT")


def insert(db, p):
    source, session = p["source"], p["session_id"]
    existing = db.execute("SELECT checksum FROM sessions WHERE source=? AND session=?", (source, session)).fetchone()
    if existing:
        if existing[0] != digest(p):
            # An old projection never recorded environment provenance. Replaying it
            # must neither upgrade the evidence nor turn it into a new observation.
            legacy = {stage: {k: v for k, v in d.items() if k != "empty_env"}
                      for stage, d in p["diagnostics"].items()}
            require(existing[0] == digest(dict(p, diagnostics=legacy)))
        return "duplicate"
    app, build = p["app_id"], p["game_build"]
    context = {key: p[key] for key in ("environment", "runtime", "configuration", "protium_version")}
    db.execute("INSERT OR IGNORE INTO games VALUES(?)", (app,))
    db.execute("INSERT OR IGNORE INTO builds VALUES(?,?)", (app, build))
    db.execute("INSERT OR IGNORE INTO environments VALUES(?,?)", (digest(context), encode(context)))
    key = db.execute("INSERT INTO sessions VALUES(NULL,?,?,?,?,?,?,?,?,?)",
                     (source, session, app, build, digest(context), p["observed_at"], p["verification"],
                      p["scenario_id"], digest(p))).lastrowid
    db.executemany("INSERT INTO lifecycle VALUES(?,?,?)",
                   [(key, stage, p["lifecycle"][stage]) for stage in STAGES])
    for stage, detail in p["diagnostics"].items():
        db.execute("INSERT INTO diagnostics VALUES(?,?,?,?,?)",
                   (key, source, stage, detail["identity"], encode(detail)))
    if p["failure"]:
        db.execute("INSERT INTO failures VALUES(?,?)", (key, encode(p["failure"])))
    if p["fingerprint"]:
        db.execute("INSERT INTO fingerprints VALUES(?,?)", (key, encode(p["fingerprint"])))
    return "stored"


def sessions(db, app=None, observed_only=False, latest_only=False):
    query = """SELECT s.id,source,session,app,build,observed,verification,scenario,checksum,env,
               e.data,f.data,p.data FROM sessions s JOIN environments e ON e.id=s.env
               LEFT JOIN failures f ON f.id=s.id LEFT JOIN fingerprints p ON p.id=s.id"""
    if latest_only:
        # One indexed lookup per title. Never load a peer's entire history.
        query += """ WHERE s.id IN (SELECT (SELECT id FROM sessions WHERE app=g.app AND source='observed'
                     ORDER BY observed DESC,id DESC LIMIT 1) FROM games g)"""
    elif app:
        query += " WHERE app=?"
        if observed_only:
            query += " AND source='observed'"
    for row in db.execute(query + " ORDER BY observed DESC,s.id DESC", (app,) if app else ()):
        key, source, session, game, build, stamp, verification, scenario, checksum, env, data, failure, fp = row
        context = json.loads(data)
        require(digest(context) == env)
        stages = dict(db.execute("SELECT stage,status FROM lifecycle WHERE id=?", (key,)))
        require(set(stages) == set(STAGES))
        diagnostics = {}
        for stage, identity, payload in db.execute("SELECT stage,identity,data FROM diagnostics WHERE id=?", (key,)):
            detail = json.loads(payload)
            require(detail["identity"] == identity)
            diagnostics[stage] = detail
        profile = dict(schema_version=PROFILE_VERSION, source=source, session_id=session, app_id=game,
                       game_build=build, observed_at=stamp, verification=verification, scenario_id=scenario,
                       lifecycle={stage: stages[stage] for stage in STAGES}, diagnostics=diagnostics,
                       failure=json.loads(failure) if failure else None, fingerprint=json.loads(fp) if fp else None,
                       **context)
        require(digest(profile) == checksum)
        yield profile


def check_integrity(db):
    require(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)])
    require(db.execute("PRAGMA foreign_key_check").fetchone() is None)


def validate(db):
    check_integrity(db)
    return sum(1 for _ in sessions(db))


def command(args, home, checker, current=None):
    path = Path(home) / "compatibility.sqlite3"
    if args[0] == "summary":
        import runpy
        require(len(args) == 2 or (len(args) == 3 and args[2] == "--json"))
        app = field(args[1], NUMBER)
        summary = runpy.run_path(str(Path(__file__).with_name("summary.py")))["summary"]
        try:
            path.lstat()
        except FileNotFoundError:
            return summary(app, [], (), checker, current)
        with database(path) as db:
            check_integrity(db)
            history = list(sessions(db, app, observed_only=True))
            return summary(app, history, sessions(db, latest_only=True), checker, current)
    if args[0] == "compare":
        import runpy
        module = runpy.run_path(str(Path(__file__).with_name("regressions.py")))
        opts = module["options"](args[1:])
        field(opts.baseline, VERSION)
        field(opts.candidate, VERSION)
        if opts.app is not None:
            field(opts.app, NUMBER)
        with database(path) as db:
            check_integrity(db)
            report = module["analyze"](sessions(db), opts, STAGES)
        return report if opts.json else module["render"](report)
    if args[0] == "intelligence":
        import runpy
        module = runpy.run_path(str(Path(__file__).with_name("intelligence.py")))
        opts = module["options"](args[1:])
        if opts.app is not None:
            field(opts.app, NUMBER)
        if opts.version is not None:
            field(opts.version, VERSION)
        with database(path) as db:
            check_integrity(db)
            source = "synthetic" if opts.synthetic else "observed"
            report = module["analyze"](sessions(db), source, opts.app, opts.version)
        return report if opts.json else module["render"](report)
    if args[-1:] == ["--json"]:
        args = args[:-1]
    action = args[0]
    if action == "import" and len(args) == 2:
        fd = os.open(args[1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            require(stat.S_ISREG(os.fstat(fd).st_mode))
            raw = stream.read(1048577)
        require(len(raw) <= 1048576)
        profile = project(json.loads(raw.decode("utf-8"), object_pairs_hook=checker["unique"]), checker)
        with database(path, write=True) as db:
            return {"status": insert(db, profile)}
    if args == ["validate"]:
        with database(path) as db:
            return {"valid": True, "schema_version": PROFILE_VERSION, "database_version": DB_VERSION,
                    "sessions": validate(db)}
    require(action in ("profile", "history", "evidence") and len(args) == 2)
    app = field(args[1], NUMBER)
    with database(path) as db:
        result = {"observed": [], "synthetic": []}
        for profile in sessions(db, app):
            group = result[profile["source"]]
            if action == "profile" and group:
                continue
            if action == "evidence":
                profile = {k: profile[k] for k in ("app_id", "game_build", "protium_version", "session_id",
                                                   "verification", "diagnostics", "failure", "fingerprint", "lifecycle")}
            group.append(profile)
        return {"schema_version": PROFILE_VERSION, "app_id": app, **result}
