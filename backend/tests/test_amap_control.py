import asyncio
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import AsyncMock, patch
from time import monotonic

from app.services.amap_control import Budget, BudgetExceeded, Gate, QueryRun, bind, current
from app.services.graph_amap_mcp import AmapAccessBlocked, GraphAmapMCP


class ControlTests(unittest.TestCase):
    def test_thread_and_loop_sharing(self):
        gate = Gate(100)
        starts = []

        async def work():
            async with QueryRun(gate=gate).permit("maps_search_detail"):
                starts.append(monotonic())
                self.assertEqual(gate.active, 1)
                await asyncio.sleep(.015)

        with ThreadPoolExecutor(3) as pool:
            list(pool.map(lambda _: asyncio.run(work()), range(3)))
        self.assertTrue(all(b-a >= .014 for a, b in zip(starts, starts[1:])))
        self.assertEqual(gate.active, 0)

    def test_cancel_and_budget(self):
        async def check():
            run = QueryRun(gate=Gate(100), batch=Budget(1))
            with self.assertRaises(asyncio.CancelledError):
                async with run.permit("maps_search_detail"):
                    raise asyncio.CancelledError
            with self.assertRaises(BudgetExceeded):
                async with run.permit("maps_search_detail"):
                    self.fail()
            self.assertEqual(run.gate.active, 0)
            self.assertEqual(run.batch.used, 1)
        asyncio.run(check())

    def test_retry_and_stop(self):
        run = QueryRun(gate=None, batch=Budget(8))
        with bind(current, run), patch.object(GraphAmapMCP, "_request", side_effect=[
            AmapAccessBlocked("10020"), {"pois": []}, AmapAccessBlocked("10003")
        ]) as send, patch("asyncio.sleep", new_callable=AsyncMock):
            asyncio.run(GraphAmapMCP._call(None, "maps_text_search", {}))
            for _ in range(2):
                with self.assertRaises(AmapAccessBlocked):
                    asyncio.run(GraphAmapMCP._call(None, "maps_text_search", {}))
            self.assertEqual(send.call_count, 3)
            self.assertEqual(run.batch.stop, "daily")
            self.assertEqual(run.events[0]["code"], "10020")

    def test_coalesce_isolate_and_retry(self):
        async def check():
            run = QueryRun()
            valid = {"id": "p", "name": "park", "location": "113,23"}
            fetch = AsyncMock(side_effect=[RuntimeError(), {}, valid, valid])
            with self.assertRaises(RuntimeError):
                await run.detail("p", fetch)
            self.assertEqual(await run.detail("p", fetch), {})
            self.assertEqual(await run.detail("p", fetch), valid)
            await run.detail("p", fetch)
            await QueryRun().detail("p", fetch)
            self.assertEqual(fetch.await_count, 4)

            async def slow():
                await asyncio.sleep(.02)
                return valid

            call = AsyncMock(side_effect=slow)
            run = QueryRun()
            await asyncio.gather(*(run.detail("p", call) for _ in range(4)))
            self.assertEqual(call.await_count, 1)
            self.assertEqual(len(run.events), 3)
        asyncio.run(check())

    def test_fill_to_valid_unique_target(self):
        from benchmarks.offline import OfflineMap
        from app.services.amap_control import section
        adapter = GraphAmapMCP("offline")
        offline = OfflineMap()
        adapter._client = offline.session
        original = adapter._request

        async def lookup(client, name, args):
            if name == "maps_text_search":
                return {"pois": [{"id": i} for i in ["a", "a", "bad", "b", "c"]]}
            if args["id"] == "bad":
                return {"id": "bad", "location": "999,999"}
            return await original(client, name, args)

        with bind(current, QueryRun(gate=None)), section("breakfast_pois", 2), patch.object(
                GraphAmapMCP, "_request", side_effect=lookup) as calls:
            from app.services.poi_candidates import valid_pois
            rows = valid_pois(adapter.search_pois("test", "test", 5))
            self.assertEqual([x["id"] for x in rows], ["a", "b"])
            self.assertEqual(calls.await_count, 4)

    def test_web_and_mcp_share_budget(self):
        from app.services.amap_web import AmapClient
        from unittest.mock import Mock

        response = Mock()
        response.json.return_value = {"status": "1"}
        client = AmapClient("fake", http_get=Mock(return_value=response))
        run = QueryRun(gate=None, limit=1)
        with bind(current, run):
            client._get("https://offline.invalid/detail")
            with self.assertRaises(AmapAccessBlocked):
                asyncio.run(GraphAmapMCP._call(None, "maps_weather", {}))
        self.assertEqual(run.events[0]["tool"], "web_detail")
        self.assertEqual(run.budget.used, 1)

    def test_rate_spacing_and_unknown_codes(self):
        gate = Gate(2)
        with patch("app.services.amap_control.monotonic", side_effect=[1, 1.25, 1.5]):
            self.assertEqual(gate.delay(False), 0)
            self.assertEqual(gate.delay(False), .25)
            self.assertEqual(gate.delay(False), 0)
        run = QueryRun(gate=None)
        with bind(current, run), patch.object(GraphAmapMCP, "_request", side_effect=RuntimeError("private")):
            with self.assertRaises(RuntimeError):
                asyncio.run(GraphAmapMCP._call(None, "maps_weather", {}))
        self.assertEqual(run.events[0]["code"], "unknown")
        self.assertNotIn("private", str(run.events))

    def test_local_stop_reason_is_not_an_upstream_error(self):
        self.assertIn("本地", AmapAccessBlocked("budget").reason)
        self.assertIn("频率", AmapAccessBlocked("10020").reason)
        self.assertNotIn("private", AmapAccessBlocked("private").reason)
