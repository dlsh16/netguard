"""Stable agent identity; IP/name conflicts must not merge device histories."""
from typing import Optional
import ipaddress

from fastapi import HTTPException
from pydantic import BaseModel, Field


class AgentIdentity(BaseModel):
    agent_id: Optional[str] = Field(default=None, pattern=r'^[0-9a-f]{64}$')


def validate_agent_address(value):
    address = ipaddress.ip_address(str(value))
    checked = getattr(address, 'ipv4_mapped', None) or address
    if checked.is_link_local or checked.is_unspecified or checked.is_loopback or checked.is_multicast or checked.is_reserved or (checked.version == 4 and checked.packed[0] == 0):
        raise ValueError('Agent IP must be a unicast management address, not APIPA/link-local, loopback, unspecified or multicast. Check the Agent route/report_ip.')
    return str(address)


async def init_agent_identity_schema(conn):
    await conn.execute('''
        ALTER TABLE devices ADD COLUMN IF NOT EXISTS agent_id VARCHAR(64);
        CREATE UNIQUE INDEX IF NOT EXISTS idx_devices_agent_identity
            ON devices(agent_id) WHERE agent_id IS NOT NULL;
        CREATE TABLE IF NOT EXISTS agent_check_access (
            device_id INTEGER PRIMARY KEY REFERENCES devices(id) ON DELETE CASCADE,
            token_hash TEXT UNIQUE NOT NULL,last_seen TIMESTAMPTZ,created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
    ''')


async def report_device(conn, ip_address, agent_id=None):
    if agent_id:
        rows = await conn.fetch('''SELECT id FROM devices WHERE agent_id=$1
            AND ip_address=$2::inet AND type='server' AND enabled=TRUE''', agent_id, str(ip_address))
    else:
        rows = await conn.fetch('''SELECT id FROM devices WHERE ip_address=$1::inet
            AND type='server' AND enabled=TRUE''', str(ip_address))
    if len(rows) != 1:
        raise HTTPException(409, 'Agent identity/IP is missing, stale or ambiguous. Register this server first; do not merge devices by name.')
    return rows[0]['id']
