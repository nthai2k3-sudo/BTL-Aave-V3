import json
import os
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from time import sleep
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .data import POOL, SNAPSHOT_BLOCK, SNAPSHOT_FIELDS, write_csv, write_json
from .model import Position

WETH = "0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2"
USDC = "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48"
GRAPH_ID = "Cd2gEDVeqnjBn1hSeqFMitw8Q1iiyV9FYUZkLNRcL87g"
GRAPH_URL = f"https://gateway.thegraph.com/api/subgraphs/id/{GRAPH_ID}"
RAY = 10**27
CUTOFF = datetime(2025, 10, 10, 20, tzinfo=UTC)

RESERVES = """
query Reserves($block: Int!, $assets: [Bytes!]!) {
  reserves(block: {number: $block}, where: {underlyingAsset_in: $assets}) {
    id underlyingAsset pool { id pool }
  }
}
"""
USERS = """
query Candidates($block: Int!, $reserve: String!, $pool: String!, $cursor: ID!, $size: Int!) {
  userReserves(block: {number: $block}, first: $size, orderBy: id, orderDirection: asc,
    where: {reserve: $reserve, id_gt: $cursor, scaledVariableDebt_gt: "0"}) {
    id
    user {
      id
      eModeCategoryId { id liquidationThreshold assets(first: 1000) { asset collateral } }
      reserves(first: 1000, where: {pool: $pool}) {
        reserve { underlyingAsset reserveLiquidationThreshold }
        usageAsCollateralEnabledOnUser scaledATokenBalance scaledVariableDebt principalStableDebt
      }
    }
  }
}
"""


def _post(url: str, payload: dict, **headers):
    request = Request(url, json.dumps(payload).encode(), {
        "Content-Type": "application/json", "User-Agent": "AaveV3-ABM/1.0", **headers,
    })
    try:
        with urlopen(request, timeout=30) as response:
            return json.load(response)
    except HTTPError as error:
        raise ValueError(f"Data source returned HTTP {error.code}.") from None
    except URLError as error:
        raise ValueError(f"Data source connection failed: {type(error.reason).__name__}.") from None


def retry_source(call, *args):
    for delay in (0, 2, 5, 12):
        sleep(delay)
        try:
            return call(*args)
        except (TimeoutError, ConnectionError, ValueError) as error:
            transient = isinstance(error, OSError) or str(error).startswith((
                "Data source connection failed", "Data source returned HTTP 429",
                "Data source returned HTTP 5", "The Graph: bad indexers",
                "The Graph: indexer error", "The Graph: timeout",
            ))
            if not transient or delay == 12:
                raise


def rpc(url: str, method: str, *params):
    response = _post(url, {"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
    if "error" in response or "result" not in response:
        error = response.get("error") or {}
        raise ValueError(f"{method} returned an invalid response (RPC code {error.get('code', 'unknown')}).")
    return response["result"]


def graph_token(path: Path) -> str:
    token = os.environ.get("THEGRAPH_API_KEY")
    if not token and path.is_file():
        token = path.read_text(encoding="utf-8-sig").strip()
    if not token or not token.strip() or any(character.isspace() for character in token.strip()):
        raise ValueError("Configure THEGRAPH_API_KEY or a local .graph-api-key file first.")
    return token.strip()


def _graph(query: str, variables: dict, token: str):
    response = _post(GRAPH_URL, {"query": query, "variables": variables},
                     Authorization=f"Bearer {token}")
    if response.get("errors"):
        message = str(response["errors"][0].get("message", "unknown GraphQL error"))
        raise ValueError(f"The Graph: {message.replace(token, '[redacted]')}")
    return response["data"]


def snapshot_position(user: dict, income_index: int, debt_index: int) -> Position | None:
    active_collateral = []
    active_debt = []
    for item in user["reserves"]:
        reserve = item["reserve"]
        address = reserve["underlyingAsset"].lower()
        supplied = int(item["scaledATokenBalance"])
        borrowed = int(item["scaledVariableDebt"])
        historical_stable = int(item["principalStableDebt"])
        if historical_stable:
            raise ValueError("A nonzero legacy stable balance needs an archival balance check.")
        if supplied and item["usageAsCollateralEnabledOnUser"]:
            active_collateral.append((address, supplied, int(reserve["reserveLiquidationThreshold"])))
        if borrowed:
            active_debt.append((address, borrowed))
    if [item[0] for item in active_collateral] != [WETH] or [item[0] for item in active_debt] != [USDC]:
        return None
    _, supplied, threshold = active_collateral[0]
    mode = user["eModeCategoryId"]
    if mode and any(asset["asset"].lower() == WETH and asset["collateral"] for asset in mode["assets"]):
        threshold = int(mode["liquidationThreshold"])
    collateral_units = supplied * income_index // RAY
    debt_units = (active_debt[0][1] * debt_index + RAY - 1) // RAY
    return Position(
        user["id"].lower(), Decimal(collateral_units).scaleb(-18),
        Decimal(debt_units).scaleb(-6), Decimal(threshold).scaleb(-4),
    )


def pull_snapshot(destination: Path, rpc_url: str, key_path: Path, block: int = SNAPSHOT_BLOCK,
                  *, cutoff: datetime = CUTOFF, page_size: int = 200) -> dict:
    token = graph_token(key_path)
    if int(rpc(rpc_url, "eth_chainId"), 16) != 1:
        raise ValueError("Snapshot requires Ethereum Mainnet (chain_id=1).")
    headers = [rpc(rpc_url, "eth_getBlockByNumber", hex(n), False) for n in (block, block + 1)]
    times = [datetime.fromtimestamp(int(header["timestamp"], 16), UTC) for header in headers]
    if not times[0] < cutoff <= times[1]:
        raise ValueError("Ethereum headers do not bracket the approved snapshot cutoff.")

    def pool_view(selector, asset):
        result = rpc(rpc_url, "eth_call", {"to": POOL, "data": selector + asset[2:].zfill(64)}, hex(block))
        return int(result, 16)

    income_idx = pool_view("0xd15e0053", WETH)
    debt_idx = pool_view("0x386497fd", USDC)
    config = pool_view("0xc44b11f7", WETH)
    reserve_bonus = Decimal((config >> 32) & 65535).scaleb(-4) - 1
    reserves = retry_source(_graph, RESERVES, {"block": block, "assets": [WETH, USDC]}, token)["reserves"]
    matched = {row["underlyingAsset"].lower(): row for row in reserves
               if (row["pool"]["pool"] or "").lower() == POOL}
    if set(matched) != {WETH, USDC}:
        raise ValueError("Subgraph did not identify both reserves of the expected Aave V3 Pool.")
    usdc_reserve = matched[USDC]
    variables = {"block": block, "reserve": usdc_reserve["id"], "pool": usdc_reserve["pool"]["id"],
                 "cursor": "", "size": page_size}
    rows = []
    checked = 0
    while True:
        page = retry_source(_graph, USERS, variables, token)["userReserves"]
        if not page:
            break
        if any(row["id"] <= variables["cursor"] for row in page):
            raise ValueError("Candidate pagination did not advance.")
        variables["cursor"] = page[-1]["id"]
        for row in page:
            checked += 1
            position = snapshot_position(row["user"], income_idx, debt_idx)
            if position:
                rows.append(dict(zip(SNAPSHOT_FIELDS, (
                    1, POOL, block, times[0].isoformat(), position.account,
                    position.collateral, position.debt, position.threshold,
                ))))
    if not rows:
        raise ValueError("The snapshot returned no eligible WETH/USDC positions.")
    if len({row["account"] for row in rows}) != len(rows):
        raise ValueError("Subgraph returned duplicate users.")
    metadata = {
        "chain_id": 1, "pool_address": POOL, "cutoff_utc": cutoff,
        "block_number": block, "block_time_utc": times[0], "block_hash": headers[0]["hash"],
        "next_block_time_utc": times[1], "subgraph": GRAPH_ID,
        "candidate_users": checked, "selected_positions": len(rows),
        "weth_reserve_bonus_fraction": reserve_bonus,
        "weth_normalized_income": income_idx, "usdc_normalized_variable_debt": debt_idx,
        "extracted_utc": datetime.now(UTC),
    }
    write_csv(destination / "snapshot_indexed.csv", SNAPSHOT_FIELDS, rows)
    write_csv(destination / "snapshot.csv", SNAPSHOT_FIELDS, rows)
    write_json(destination / "snapshot_manifest.json", metadata)
    return metadata


