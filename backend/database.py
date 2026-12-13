"""
TimescaleDB (PostgreSQL) connection and schema initialization.
"""
import json
import logging
from datetime import datetime
from typing import Optional

import asyncpg

from config import settings

logger = logging.getLogger('netguard.db')

_pool: Optional[asyncpg.Pool] = None


async def get_db_pool() -> asyncpg.Pool:
    global _pool
    if _pool is None:
        _pool = await asyncpg.create_pool(
            host=settings.DB_HOST,
            port=settings.DB_PORT,
            user=settings.DB_USER,
            password=settings.DB_PASSWORD,
            database=settings.DB_NAME,
            min_size=2,
            max_size=10,
            command_timeout=30,
        )
    return _pool


async def close_db_pool():
    global _pool
    if _pool:
        await _pool.close()
        _pool = None


async def init_db(*, initial_admin_hash: Optional[str] = None):
    """Create TimescaleDB hypertables and supporting tables."""
    pool = await get_db_pool()
    async with pool.acquire() as conn:
        await conn.execute("SELECT pg_advisory_lock(hashtext('netguard_schema_init'));")
        try:
            await _init_db_locked(conn, initial_admin_hash=initial_admin_hash)
            from operations_schema import init_operations_schema
            await init_operations_schema(conn)
            from retire_uploads import retire_manual_reports
            await retire_manual_reports(conn)
            await conn.execute('''INSERT INTO changelog(version,title,body,changes,created_by,released_at)
                SELECT 'v1.2.78','Rocky 서비스 기동 오류 수정','서비스 계정 홈이 /home 아래인 경우 asyncpg 키 경로 접근 오류 방지',
                    $1::jsonb,'system','2026-12-13'::timestamptz
                WHERE NOT EXISTS(SELECT 1 FROM changelog WHERE version='v1.2.78')''',
                json.dumps(['deploy/systemd/netguard.service: HOME=/opt/netguard 지정, ProtectHome 유지',
                            'scripts/install_rocky.sh: 기동 실패 시 상태와 DB 재초기화 금지 안내',
                            'docs: v1.2.77 설치 중단 서버용 서비스 설정 복구 절차'],ensure_ascii=False))
            await conn.execute('''INSERT INTO changelog(version,title,body,changes,created_by,released_at)
                SELECT 'v1.2.77','Rocky Linux 10.2 폐쇄망 신규 설치','신규 서버용 배포본. 기존 운영 DB 복구와 분리',
                    $1::jsonb,'system','2026-12-13'::timestamptz
                WHERE NOT EXISTS(SELECT 1 FROM changelog WHERE version='v1.2.77')''',
                json.dumps(['scripts/collect_rocky102.py, build_release.py: Rocky 10.2 x86_64 RPM 저장소와 Linux wheel 동봉',
                            'scripts/install_rocky.sh, install_prerequisites_rocky.sh: PGDG 18.7 공급원·버전 확인 및 기존 DB 보호',
                            'scripts/bootstrap_server.py, backend/database.py: 최초 관리자 암호를 계정 생성 시 직접 반영',
                            'docs: Rocky 신규 설치, 운영 및 업데이트 안내'],ensure_ascii=False))
            await conn.execute('''INSERT INTO changelog(version,title,body,changes,created_by,released_at)
                SELECT 'v1.2.76','신규 설치 안전장치 및 DB 복구 도구','v1.2.75 폐기 유지. Agent 수집 기능 변경 없음',
                    $1::jsonb,'system','2026-12-12'::timestamptz
                WHERE NOT EXISTS(SELECT 1 FROM changelog WHERE version='v1.2.76')''',
                json.dumps(['scripts/recover_postgresql_pgdg.sh: 확인된 운영 장애 전용 원상 복구, 기존 DB/설정 보존',
                            'scripts/install_rocky.sh, install_windows.ps1, bootstrap_server.py: 신규 전용 설치, 기존 DB 덮어쓰기 차단',
                            'deploy/systemd/netguard.service: 자동 시작, 단일 worker, 설정 저장 디렉터리 권한',
                            'scripts/collect_python_wheels.py, build_release.py: OS별 오프라인 의존성 및 날짜별 ZIP',
                            'docs: Windows/Rocky 설치·운영 및 복구 안내 갱신. 사용자 요청으로 실행 테스트 미실시'],ensure_ascii=False))
            await conn.execute('''INSERT INTO changelog(version,title,body,changes,created_by,released_at)
                SELECT 'v1.2.74','점검 HTML 및 RSS 보안 업데이트 권고','중앙 서버·웹 갱신, Agent 변경 없음',
                    $1::jsonb,'system','2026-11-30'::timestamptz
                WHERE NOT EXISTS(SELECT 1 FROM changelog WHERE version='v1.2.74')''',
                json.dumps(['backend/security/check_export.py, api/check_export_routes.py, assets/check_report: 독립 실행 HTML 보고서 다운로드',
                            'backend/security/advisories.py, api/advisory_routes.py, config.py: RSS 기본 5분 동기화 및 설정 저장·즉시 적용',
                            'backend/app.py, api/routes.py: 로컬 NVD 실행 종료 및 기존 API 410 안내, 기존 캐시 보존',
                            'frontend/index.html, js/dashboard.js, js/operations.js, css: CVE 숫자 삭제·4개 요약 재배치·메뉴 이름 변경',
                            'docs/GUIDE.md, HTML_RSS_UPDATE_v1.2.74.md: Windows/Rocky 설치·운영 갱신'],ensure_ascii=False))
            await conn.execute('''INSERT INTO changelog(version,title,body,changes,created_by,released_at)
                SELECT 'v1.2.73','Agent 관리 IP 검증 및 점검 PDF','Windows/Linux Agent 및 중앙 서버 갱신 필요',
                    $1::jsonb,'system','2026-11-30'::timestamptz
                WHERE NOT EXISTS(SELECT 1 FROM changelog WHERE version='v1.2.73')''',
                json.dumps(['Agent/APIs: APIPA 주소 등록 차단, 동일 Agent ID의 IP 교정 시 이력 유지',
                            'agent/manage_agent_config.ps1: 비밀값 없는 IP 조회 및 report_ip 변경',
                            'backend/security/check_pdf.py, api/check_pdf_routes.py: 한글 점검 PDF 다운로드',
                            'frontend/index.html, js/operations.js, css/operations.css: PDF 버튼 및 관리 IP 경고',
                            'requirements.txt, backend/assets/fonts: 폐쇄망 PDF 구성 요소',
                            'docs/GUIDE.md: Windows/Rocky 설치·운영 및 Impeccable 디자인 검토'],ensure_ascii=False))
            await conn.execute('''INSERT INTO changelog(version,title,body,changes,created_by,released_at)
                SELECT 'v1.2.69','Agent 자동 연결 및 서버 점검 개편','수동 업로드 보고서 삭제 포함',
                    $1::jsonb,'system','2026-11-29'::timestamptz
                WHERE NOT EXISTS(SELECT 1 FROM changelog WHERE version='v1.2.69')''',
                json.dumps(['Agent 연결키 자동 생성·등록 및 기존 설정 보존 갱신·제거 도구',
                            '서버 점검 메뉴 개편 및 수동 업로드 기록·파일 정리',
                            '보안공지 영향 후보 서버명/IP 중복 제거 및 소프트웨어 메뉴 이동',
                            '삭제된 Agent 재등록 차단 및 관리자 명시적 복원'],ensure_ascii=False))
            await conn.execute('''INSERT INTO changelog(version,title,body,changes,created_by,released_at)
                SELECT 'v1.2.68','보안공지 RSS 및 원격 점검','기존 데이터 보존형 기능 확장',
                    $1::jsonb,'system','2026-11-27'::timestamptz
                WHERE NOT EXISTS(SELECT 1 FROM changelog WHERE version='v1.2.68')''',
                json.dumps(['KISA 보안공지 RSS / 오프라인 XML 반입 / API Provider 확장 경계',
                            '서버별 관리자 원격 취약점·정기 점검 및 실행 날짜 조회',
                            '정보자산목록 XLSX 다운로드',
                            '스위치 링크 Up/Down 상태 전이 및 재시작 중복 방지'],ensure_ascii=False))
        finally:
            await conn.execute("SELECT pg_advisory_unlock(hashtext('netguard_schema_init'));")


async def _init_db_locked(conn, *, initial_admin_hash: Optional[str] = None):
    """Initialize schema while holding the process-wide DB advisory lock."""
    # TimescaleDB extension (optional ??plain PostgreSQL works without it)
    try:
        await conn.execute("CREATE EXTENSION IF NOT EXISTS timescaledb CASCADE;")
    except Exception as e:
        logger.warning(f"TimescaleDB extension not available (dev mode): {e}")

    # --- Devices ---
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS devices (
            id          SERIAL PRIMARY KEY,
            name        VARCHAR(100) UNIQUE NOT NULL,
            type        VARCHAR(50)  NOT NULL,  -- server/switch/env/ups/rpi
            ip_address  INET         NOT NULL,
            snmp_version VARCHAR(10) DEFAULT 'v2c',
            community   VARCHAR(100) DEFAULT 'public',
            snmp_v3_user VARCHAR(100),
            snmp_v3_auth VARCHAR(200),
            snmp_v3_priv VARCHAR(200),
            snmp_v3_security_level VARCHAR(20) DEFAULT 'authPriv',
            snmp_v3_auth_protocol VARCHAR(20) DEFAULT 'SHA',
            snmp_v3_priv_protocol VARCHAR(20) DEFAULT 'AES',
            os_version  VARCHAR(200),
            location    VARCHAR(200),
            enabled     BOOLEAN      DEFAULT TRUE,
            created_at  TIMESTAMPTZ  DEFAULT NOW(),
            updated_at  TIMESTAMPTZ  DEFAULT NOW()
        );
    """)
    for column, ddl in [
        ("snmp_v3_security_level", "ALTER TABLE devices ADD COLUMN IF NOT EXISTS snmp_v3_security_level VARCHAR(20) DEFAULT 'authPriv'"),
        ("snmp_v3_auth_protocol", "ALTER TABLE devices ADD COLUMN IF NOT EXISTS snmp_v3_auth_protocol VARCHAR(20) DEFAULT 'SHA'"),
        ("snmp_v3_priv_protocol", "ALTER TABLE devices ADD COLUMN IF NOT EXISTS snmp_v3_priv_protocol VARCHAR(20) DEFAULT 'AES'"),
    ]:
        try:
            await conn.execute(ddl)
        except Exception as e:
            logger.warning(f"Device SNMP v3 column migration failed ({column}): {e}")

    from agent_identity import init_agent_identity_schema
    await init_agent_identity_schema(conn)
    from software_inventory import init_inventory_schema
    await init_inventory_schema(conn)

    # --- Metrics (hypertable for time-series) ---
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS metrics (
            time        TIMESTAMPTZ  NOT NULL,
            device_id   INTEGER      NOT NULL REFERENCES devices(id),
            metric_name VARCHAR(100) NOT NULL,
            value       DOUBLE PRECISION NOT NULL,
            unit        VARCHAR(20)
        );
    """)
    try:
        await conn.execute("""
            SELECT create_hypertable('metrics','time', if_not_exists => TRUE);
        """)
    except Exception as e:
        logger.warning(f"Hypertable creation (may already exist): {e}")

    # Compression policy (after 7 days)
    try:
        await conn.execute("""
            ALTER TABLE metrics SET (
                timescaledb.compress,
                timescaledb.compress_segmentby = 'device_id,metric_name'
            );
        """)
        await conn.execute("""
            SELECT add_compression_policy('metrics', INTERVAL '7 days', if_not_exists => TRUE);
        """)
    except Exception as e:
        logger.debug(f"Compression policy (may already exist): {e}")

    # Retention policy (keep 90 days by default)
    try:
        await conn.execute("""
            SELECT add_retention_policy('metrics', INTERVAL '90 days', if_not_exists => TRUE);
        """)
    except Exception as e:
        logger.debug(f"Retention policy (may already exist): {e}")

    # --- Events ---
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS events (
            id          SERIAL PRIMARY KEY,
            time        TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
            device_id   INTEGER      REFERENCES devices(id),
            severity    VARCHAR(20)  NOT NULL,  -- critical/warning/info
            category    VARCHAR(50),
            message     TEXT         NOT NULL,
            raw_data    JSONB,
            status      VARCHAR(20)  DEFAULT 'active',  -- active/acknowledged/resolved
            resolved_at TIMESTAMPTZ,
            acknowledged_by VARCHAR(100)
        );
    """)

    # --- Thresholds ---
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS thresholds (
            id          SERIAL PRIMARY KEY,
            device_id   INTEGER      REFERENCES devices(id),
            metric_name VARCHAR(100) NOT NULL,
            warn_value  DOUBLE PRECISION,
            crit_value  DOUBLE PRECISION,
            direction   VARCHAR(10)  DEFAULT 'above',  -- above/below
            enabled     BOOLEAN      DEFAULT TRUE,
            UNIQUE(device_id, metric_name)
        );
    """)

    # --- CVE / Vulnerability tracking ---
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS vulnerabilities (
            id          SERIAL PRIMARY KEY,
            cve_id      VARCHAR(30)  UNIQUE NOT NULL,
            cwe_id      VARCHAR(30),
            cvss_score  DECIMAL(4,1),
            cvss_vector VARCHAR(200),
            severity    VARCHAR(20),
            description TEXT,
            published_at TIMESTAMPTZ,
            modified_at  TIMESTAMPTZ,
            raw_data    JSONB
        );
    """)

    await conn.execute("""
        CREATE TABLE IF NOT EXISTS device_vulnerabilities (
            device_id   INTEGER NOT NULL REFERENCES devices(id),
            vuln_id     INTEGER NOT NULL REFERENCES vulnerabilities(id),
            detected_at TIMESTAMPTZ DEFAULT NOW(),
            patched     BOOLEAN DEFAULT FALSE,
            patched_at  TIMESTAMPTZ,
            PRIMARY KEY (device_id, vuln_id)
        );
    """)

    await conn.execute("""
        CREATE TABLE IF NOT EXISTS cve_completions (
            cve_id       VARCHAR(30) PRIMARY KEY,
            completed_at TIMESTAMPTZ DEFAULT NOW(),
            completed_by VARCHAR(100)
        );
    """)

    # --- Server maintenance/security script results ---
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS check_items (
            id          SERIAL PRIMARY KEY,
            code        VARCHAR(100) UNIQUE NOT NULL,
            name        VARCHAR(300) NOT NULL,
            category    VARCHAR(120) NOT NULL,
            severity    VARCHAR(20) DEFAULT 'medium',
            description TEXT,
            created_at  TIMESTAMPTZ DEFAULT NOW()
        );
    """)

    await conn.execute("""
        CREATE TABLE IF NOT EXISTS check_runs (
            id           SERIAL PRIMARY KEY,
            run_type     VARCHAR(40) NOT NULL,
            source_tool  VARCHAR(120),
            report_title VARCHAR(300) NOT NULL,
            status       VARCHAR(30) DEFAULT 'completed',
            started_at   TIMESTAMPTZ,
            completed_at TIMESTAMPTZ DEFAULT NOW(),
            notes        TEXT,
            created_at   TIMESTAMPTZ DEFAULT NOW()
        );
    """)

    await conn.execute("""
        CREATE TABLE IF NOT EXISTS report_files (
            id            SERIAL PRIMARY KEY,
            run_id        INTEGER NOT NULL REFERENCES check_runs(id) ON DELETE CASCADE,
            original_name VARCHAR(300) NOT NULL,
            stored_name   VARCHAR(300) NOT NULL,
            mime_type     VARCHAR(160),
            size_bytes    BIGINT DEFAULT 0,
            storage_path  TEXT NOT NULL,
            uploaded_at   TIMESTAMPTZ DEFAULT NOW()
        );
    """)

    await conn.execute("""
        CREATE TABLE IF NOT EXISTS check_results (
            id              SERIAL PRIMARY KEY,
            run_id          INTEGER NOT NULL REFERENCES check_runs(id) ON DELETE CASCADE,
            device_id       INTEGER NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
            check_item_id   INTEGER NOT NULL REFERENCES check_items(id) ON DELETE CASCADE,
            result_status   VARCHAR(20) NOT NULL,
            result_value    TEXT,
            evidence        TEXT,
            recommendation  TEXT,
            checked_at      TIMESTAMPTZ DEFAULT NOW(),
            UNIQUE (run_id, device_id, check_item_id)
        );
    """)

    # --- Notification log ---
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS notification_log (
            id          SERIAL PRIMARY KEY,
            time        TIMESTAMPTZ DEFAULT NOW(),
            channel     VARCHAR(20),  -- email/kakao
            recipient   TEXT,
            event_id    INTEGER REFERENCES events(id) ON DELETE SET NULL,
            status      VARCHAR(20),
            error_msg   TEXT
        );
    """)

    # Preserve delivery history when an event is deleted from the UI.
    async with conn.transaction():
        await conn.execute("ALTER TABLE notification_log ALTER COLUMN recipient TYPE TEXT")
        await conn.execute("""
            ALTER TABLE notification_log
            DROP CONSTRAINT IF EXISTS notification_log_event_id_fkey,
            ADD CONSTRAINT notification_log_event_id_fkey
                FOREIGN KEY (event_id) REFERENCES events(id) ON DELETE SET NULL
        """)
        await conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_notification_log_event_channel
            ON notification_log(event_id, channel)
        """)

    # --- Alert rules ---
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS alert_rules (
            id          SERIAL PRIMARY KEY,
            name        VARCHAR(200) NOT NULL,
            rule_type   VARCHAR(50)  NOT NULL,  -- threshold/anomaly/pattern
            condition   JSONB        NOT NULL,
            action      JSONB        NOT NULL,
            enabled     BOOLEAN      DEFAULT TRUE,
            created_at  TIMESTAMPTZ  DEFAULT NOW()
        );
    """)

    # --- Switch error counter baselines ---
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS switch_error_baselines (
            device_id    INTEGER NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
            if_index     INTEGER NOT NULL,
            port_name    VARCHAR(200),
            in_baseline  BIGINT DEFAULT 0,
            out_baseline BIGINT DEFAULT 0,
            updated_at   TIMESTAMPTZ DEFAULT NOW(),
            PRIMARY KEY (device_id, if_index)
        );
    """)

    # --- Users ---
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id            SERIAL PRIMARY KEY,
            username      VARCHAR(100) UNIQUE NOT NULL,
            password_hash VARCHAR(300) NOT NULL,
            full_name     VARCHAR(200),
            email         VARCHAR(200),
            role          VARCHAR(20) DEFAULT 'operator',  -- admin / operator
            enabled       BOOLEAN DEFAULT TRUE,
            last_login    TIMESTAMPTZ,
            created_at    TIMESTAMPTZ DEFAULT NOW(),
            updated_at    TIMESTAMPTZ DEFAULT NOW()
        );
    """)

    # --- Changelog ---
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS changelog (
            id           SERIAL PRIMARY KEY,
            version      VARCHAR(30)  NOT NULL,
            title        VARCHAR(200) NOT NULL,
            body         TEXT,
            changes      JSONB DEFAULT '[]',
            released_at  TIMESTAMPTZ DEFAULT NOW(),
            created_by   VARCHAR(100)
        );
    """)

    # Indexes
    await conn.execute("CREATE INDEX IF NOT EXISTS idx_metrics_device_time ON metrics(device_id, time DESC);")
    await conn.execute("CREATE INDEX IF NOT EXISTS idx_events_time ON events(time DESC);")
    await conn.execute("CREATE INDEX IF NOT EXISTS idx_events_status ON events(status) WHERE status != 'resolved';")
    await conn.execute("CREATE INDEX IF NOT EXISTS idx_check_runs_completed ON check_runs(completed_at DESC);")
    await conn.execute("CREATE INDEX IF NOT EXISTS idx_check_results_device ON check_results(device_id);")
    await conn.execute("CREATE INDEX IF NOT EXISTS idx_check_results_item ON check_results(check_item_id);")
    await conn.execute("CREATE INDEX IF NOT EXISTS idx_check_results_status ON check_results(result_status);")
    await conn.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS ux_thresholds_global_metric
        ON thresholds(metric_name)
        WHERE device_id IS NULL;
    """)

    # ?? Seed: default admin user ????????????????????????????????????????????
    user_count = await conn.fetchval("SELECT COUNT(*) FROM users")
    if user_count == 0:
        from auth.jwt_handler import hash_password
        await conn.execute("""
            INSERT INTO users (username, password_hash, full_name, role)
            VALUES ('admin', $1, '시스템 관리자', 'admin')
        """, initial_admin_hash or hash_password("admin1234!"))
        logger.info("Initial administrator account created")

    # ?? Seed: initial changelog ?????????????????????????????????????????????
    cl_count = await conn.fetchval("SELECT COUNT(*) FROM changelog")
    if cl_count == 0:
        seed_entries = [
            ("v1.0.0", "초기 릴리스",
             "NetGuard SNMP 통합 모니터링 대시보드 첫 릴리스",
             ["FastAPI + TimescaleDB 기반 백엔드 구성",
              "SNMP v2c/v3 수집기 구현",
              "실시간 WebSocket 대시보드",
              "서버/스위치/UPS/환경센서 모니터링",
              "CVE 취약점 점검(NVD 로컬 캐시)",
              "이메일 및 카카오톡 알림 시스템"],
             datetime(2025, 3, 1)),
            ("v1.1.0", "대시보드 동적 데이터 반영",
             "요약 카드와 주요 수치를 실수집 데이터로 동적 업데이트",
             ["대시보드 요약 카드 실시간 반영",
              "알림 배너 하드코딩 제거",
              "사이드바 배지 동적 업데이트",
              "온습도 및 UPS 수치 매핑 보정",
              "보안 페이지 CVE 통계 동적 업데이트",
              "CVE 데이터 초기 로드 병렬 처리"],
             datetime(2025, 5, 1)),
            ("v1.2.0", "로그인, 사용자 관리, 업데이트 이력",
             "JWT 인증 및 사용자 관리 기능 추가",
             ["JWT 기반 로그인 인증",
              "사용자 추가/수정/삭제 및 비밀번호 변경",
              "역할 기반 접근 제어(관리자/운영자)",
              "업데이트 이력 페이지",
              "로그아웃 및 세션 토큰 관리"],
             datetime(2026, 5, 8)),
        ]
        await conn.executemany("""
            INSERT INTO changelog (version, title, body, changes, created_by, released_at)
            VALUES ($1, $2, $3, $4::jsonb, 'system', $5)
        """, [(v, t, b, json.dumps(c, ensure_ascii=False), d) for v, t, b, c, d in seed_entries])
        logger.info("Initial changelog seeded")

    logger.info("Database schema initialized successfully")
