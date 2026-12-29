"""Unit tests for Edit/Faceless entitlements, Razorpay plans, and admin edit-ops snapshot."""

from __future__ import annotations

import ast
import os
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from backend.services import entitlements

try:
    from backend.routers import admin_router, razorpay_router

    _HAS_API_DEPS = True
except ImportError:  # pragma: no cover - bare stdlib environments without fastapi/sqlalchemy
    admin_router = None  # type: ignore[assignment]
    razorpay_router = None  # type: ignore[assignment]
    _HAS_API_DEPS = False

_REPO_ROOT = Path(__file__).resolve().parents[2]
_IST = timezone(timedelta(hours=5, minutes=30))
_JARVIS_CUTOFF_IST = datetime(2027, 1, 1, 0, 0, 0, tzinfo=_IST)

_OPS_ENV_KEYS = (
    "EDIT_BETA_GATE",
    "EDIT_BETA_EMAILS",
    "EDIT_PRO_ENABLED",
    "EDIT_PUBLIC_LAUNCH",
    "EDIT_DEFAULT_TIER",
    "EDIT_GO_API_KEY",
    "EDIT_LLM_API_KEY",
    "REMOTION_SKILLS_MODE",
    "JARVISLABS_API_KEY",
    "RIV_JARVISLABS_API_KEY",
    "JARVISLABS_CUTOFF_ISO",
    "JARVISLABS_FREE_CUTOFF_ISO",
    "JARVISLABS_CUTOFF_OVERRIDE",
    "JARVIS_ECONOMY_CUTOFF_OVERRIDE",
    "JL_EXPIRES_OVERRIDE",
    "EDIT_JARVIS_CUTOFF_ISO",
    "OPENROUTER_API_KEY",
    "LOQ_IMAGE_BASE_URL",
    "OPENROUTER_TTS_PAID_FALLBACK",
    "OPENROUTER_PAID_TTS_FALLBACK",
    "FACELESS_IMAGE_MODEL",
    "RELATIV_EDIT_OFFLINE",
)


def _clean_env(**overrides: str) -> dict[str, str]:
    """Return a copy of os.environ with Edit/Faceless ops keys stripped, plus overrides."""
    env = {k: v for k, v in os.environ.items() if k not in _OPS_ENV_KEYS}
    env.update(overrides)
    return env


def _collect_dependency_calls(dependant) -> set:
    """Recursively collect callable dependencies attached to a FastAPI route."""
    calls = set()
    call = getattr(dependant, "call", None)
    if call is not None:
        calls.add(call)
    for sub in getattr(dependant, "dependencies", ()) or ():
        calls.update(_collect_dependency_calls(sub))
    return calls


class TestEntitlementsAndPacks(unittest.TestCase):
    def test_credit_pack_constants_and_catalog(self) -> None:
        self.assertEqual(entitlements.STARTER_PACK_CREDITS, 10_000)
        self.assertEqual(entitlements.CREATOR_PACK_CREDITS, 24_000)
        self.assertEqual(entitlements.INDIA_PACK_CREDITS, 12_000)

        catalog = entitlements.CREDIT_PACK_CATALOG
        for key, expected_credits in (
            ("starter_pack", 10_000),
            ("creator_pack", 24_000),
            ("india_pack", 12_000),
        ):
            with self.subTest(pack=key):
                self.assertIn(key, catalog)
                self.assertEqual(catalog[key]["credits"], expected_credits)

    def test_faceless_monthly_klein_cap(self) -> None:
        self.assertEqual(
            entitlements.FACELESS_MONTHLY_KLEIN_CAP,
            {"go": 35, "pro": 80, "max": 160},
        )

    def test_existing_clip_and_plan_constants_unchanged(self) -> None:
        self.assertEqual(entitlements.CLIP_CREDIT_COST, 200)
        self.assertEqual(entitlements.GO_MONTHLY_CREDITS, 20_000)
        self.assertEqual(entitlements.PRO_MONTHLY_CREDITS, 60_000)
        self.assertEqual(entitlements.MAX_MONTHLY_CREDITS, 200_000)


@unittest.skipUnless(_HAS_API_DEPS, "Requires fastapi/sqlalchemy/httpx")
class TestRazorpayPlans(unittest.TestCase):
    def test_plan_credits_match_entitlements(self) -> None:
        plans = razorpay_router.PLANS
        self.assertEqual(plans["creator_go"]["credits"], entitlements.GO_MONTHLY_CREDITS)
        self.assertEqual(plans["creator_pro"]["credits"], entitlements.PRO_MONTHLY_CREDITS)
        self.assertEqual(plans["creator_premium"]["credits"], entitlements.MAX_MONTHLY_CREDITS)

    def test_india_pack_definition(self) -> None:
        india_pack = razorpay_router.PLANS["india_pack"]
        self.assertEqual(india_pack["amount"], 49_900)
        self.assertEqual(india_pack["credits"], 12_000)
        self.assertIs(india_pack.get("is_pack"), True)


@unittest.skipUnless(_HAS_API_DEPS, "Requires fastapi/sqlalchemy/httpx")
class TestAdminEditOpsSnapshot(unittest.TestCase):
    def test_snapshot_shape_and_disabled_env_defaults(self) -> None:
        env = _clean_env(
            EDIT_BETA_GATE="1",
            EDIT_PRO_ENABLED="0",
            EDIT_PUBLIC_LAUNCH="0",
            OPENROUTER_TTS_PAID_FALLBACK="0",
        )
        now = _JARVIS_CUTOFF_IST - timedelta(hours=72)
        job_counts = {
            "edit_total": 14,
            "edit_last_7d": 5,
            "faceless_total": 9,
            "faceless_last_7d": 3,
            "db_available": True,
        }
        with mock.patch.dict(os.environ, env, clear=True):
            snapshot = admin_router.build_edit_ops_snapshot(now=now, job_counts=job_counts)

        for key in (
            "launch_gate",
            "faceless_readiness",
            "jarvis_cutoff",
            "pricing",
            "jobs",
            "generated_at",
        ):
            self.assertIn(key, snapshot)
        self.assertIsInstance(snapshot["generated_at"], str)
        self.assertTrue(snapshot["generated_at"])

        gate = snapshot["launch_gate"]
        for key in (
            "edit_beta_gate",
            "beta_email_count",
            "edit_pro_enabled",
            "edit_public_launch",
            "remotion_skills_mode",
            "default_tier",
        ):
            self.assertIn(key, gate)
        self.assertTrue(gate["edit_beta_gate"])
        self.assertFalse(gate["edit_pro_enabled"])
        self.assertFalse(gate["edit_public_launch"])

        readiness = snapshot["faceless_readiness"]
        for key in (
            "jarvislabs_configured",
            "openrouter_configured",
            "loq_image_bridge_configured",
            "paid_tts_fallback_enabled",
            "active_image_model",
            "image_routing",
            "offline_mode",
        ):
            self.assertIn(key, readiness)
        self.assertFalse(readiness["jarvislabs_configured"])
        self.assertFalse(readiness["openrouter_configured"])
        self.assertFalse(readiness["loq_image_bridge_configured"])
        self.assertFalse(readiness["paid_tts_fallback_enabled"])

        pricing = snapshot["pricing"]
        for key in ("plans", "packs", "faceless_credits", "faceless_monthly_klein_cap"):
            self.assertIn(key, pricing)
        self.assertEqual(
            pricing["faceless_monthly_klein_cap"],
            entitlements.FACELESS_MONTHLY_KLEIN_CAP,
        )

        jobs = snapshot["jobs"]
        self.assertEqual(jobs["edit_total"], 14)
        self.assertEqual(jobs["edit_last_7d"], 5)
        self.assertEqual(jobs["faceless_total"], 9)
        self.assertEqual(jobs["faceless_last_7d"], 3)
        self.assertTrue(jobs["db_available"])

    def test_snapshot_reflects_enabled_env_vars(self) -> None:
        env = _clean_env(
            EDIT_BETA_GATE="0",
            EDIT_PRO_ENABLED="1",
            EDIT_PUBLIC_LAUNCH="1",
            JARVISLABS_API_KEY="jarvis-test-key",
            OPENROUTER_API_KEY="openrouter-test-key",
            LOQ_IMAGE_BASE_URL="http://100.64.0.10:8788",
            OPENROUTER_TTS_PAID_FALLBACK="1",
        )
        now = _JARVIS_CUTOFF_IST - timedelta(hours=72)
        with mock.patch.dict(os.environ, env, clear=True):
            snapshot = admin_router.build_edit_ops_snapshot(now=now)

        gate = snapshot["launch_gate"]
        self.assertFalse(gate["edit_beta_gate"])
        self.assertTrue(gate["edit_pro_enabled"])
        self.assertTrue(gate["edit_public_launch"])

        readiness = snapshot["faceless_readiness"]
        self.assertTrue(readiness["jarvislabs_configured"])
        self.assertTrue(readiness["openrouter_configured"])
        self.assertTrue(readiness["loq_image_bridge_configured"])
        self.assertTrue(readiness["paid_tts_fallback_enabled"])

    def test_jarvis_cutoff_more_than_48h_before(self) -> None:
        now = _JARVIS_CUTOFF_IST - timedelta(hours=72)
        with mock.patch.dict(os.environ, _clean_env(), clear=True):
            cutoff = admin_router.build_edit_ops_snapshot(now=now)["jarvis_cutoff"]

        for key in ("cutoff_iso", "hours_remaining", "expired", "warning", "override_set"):
            self.assertIn(key, cutoff)
        self.assertFalse(cutoff["warning"])
        self.assertFalse(cutoff["expired"])
        self.assertFalse(cutoff["override_set"])
        self.assertGreater(cutoff["hours_remaining"], 48.0)

    def test_jarvis_cutoff_12h_before(self) -> None:
        now = _JARVIS_CUTOFF_IST - timedelta(hours=12)
        with mock.patch.dict(os.environ, _clean_env(), clear=True):
            cutoff = admin_router.build_edit_ops_snapshot(now=now)["jarvis_cutoff"]

        self.assertTrue(cutoff["warning"])
        self.assertFalse(cutoff["expired"])
        self.assertEqual(cutoff["hours_remaining"], 12.0)

    def test_jarvis_cutoff_2h_after(self) -> None:
        now = _JARVIS_CUTOFF_IST + timedelta(hours=2)
        with mock.patch.dict(os.environ, _clean_env(), clear=True):
            cutoff = admin_router.build_edit_ops_snapshot(now=now)["jarvis_cutoff"]

        self.assertTrue(cutoff["warning"])
        self.assertTrue(cutoff["expired"])
        self.assertEqual(cutoff["hours_remaining"], 0.0)

    def test_admin_edit_ops_route_registered_with_require_admin(self) -> None:
        matching_routes = [
            route
            for route in admin_router.router.routes
            if getattr(route, "path", None) == "/api/v1/admin/edit-ops"
        ]
        self.assertEqual(len(matching_routes), 1, "Expected /api/v1/admin/edit-ops route on admin_router.router")
        route = matching_routes[0]
        self.assertIn("GET", getattr(route, "methods", set()))
        dep_calls = _collect_dependency_calls(getattr(route, "dependant", None))
        self.assertIn(admin_router.require_admin, dep_calls)


class TestRouterSourceAndHelperContracts(unittest.TestCase):
    """Stdlib-only contract checks so bare Python environments still verify wiring."""

    def test_razorpay_plans_define_credits_and_india_pack(self) -> None:
        source = (_REPO_ROOT / "backend" / "routers" / "razorpay_router.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        plans_node = None
        for node in tree.body:
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id == "PLANS":
                        plans_node = node.value
                        break
        self.assertIsInstance(plans_node, ast.Dict, "PLANS dict not found in razorpay_router.py")
        keys = [k.value for k in plans_node.keys if isinstance(k, ast.Constant)]
        self.assertEqual(set(keys), {"creator_go", "creator_pro", "creator_premium", "india_pack"})
        for key_node, val_node in zip(plans_node.keys, plans_node.values):
            self.assertIsInstance(val_node, ast.Dict)
            entry_keys = {k.value for k in val_node.keys if isinstance(k, ast.Constant)}
            self.assertIn("credits", entry_keys, f"Plan {key_node.value!r} missing 'credits'")
            if isinstance(key_node, ast.Constant) and key_node.value == "india_pack":
                self.assertIn("is_pack", entry_keys)

    def test_main_mounts_razorpay_and_faceless_routers(self) -> None:
        source = (_REPO_ROOT / "backend" / "main.py").read_text(encoding="utf-8")
        self.assertIn("app.include_router(razorpay_router.router)", source)
        self.assertIn("app.include_router(faceless_router.router)", source)

    def test_admin_router_defines_edit_ops_and_snapshot_helper(self) -> None:
        source = (_REPO_ROOT / "backend" / "routers" / "admin_router.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        fn_names = {
            node.name
            for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        self.assertIn("build_edit_ops_snapshot", fn_names)
        self.assertIn("admin_edit_ops", fn_names)
        self.assertIn('@router.get("/edit-ops")', source)
        self.assertIn("Depends(require_admin)", source)


if __name__ == "__main__":
    unittest.main()
