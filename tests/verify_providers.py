"""Run with python -m tests.verify_providers. All upstream HTTP responses are fixtures."""
import os
import json
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

import httpx

from backend import tools


class Providers(unittest.TestCase):
    def setUp(self):
        keys = {name:"fixture-key" for name in
                ("KAKAO_REST_API_KEY","KMA_SERVICE_KEY","GMS_KEY")}
        patches = [patch.dict(os.environ,keys), patch.object(httpx,"request")]
        for item in patches:
            item.start()
            self.addCleanup(item.stop)
        self.http = httpx.request

    def reply(self, body, status=200):
        self.http.return_value = httpx.Response(status,json=body)

    def test_grounded_schedule(self):
        url = "https://www.koreabaseball.com/Schedule/Schedule.aspx"
        game = {"home":"한화", "away":"LG", "start":"2025-10-29T09:30:00Z",
                "venue":"대전 한화생명볼파크", "status":"closed", "source_url":url}
        def search(games, coverage="found", sources=(url,)):
            data = {"coverage":coverage, "games":games, "source_url":url}
            self.reply({"status":"completed", "output":[{"type":"web_search_call","status":"completed",
                        "action":{"sources":[{"type":"url","url":u} for u in sources]}},
                        {"type":"message","content":[{"type":"output_text","text":json.dumps(data)}]}]})
            return tools.call_tool("find_kbo_games", {"team":"한화","start_date":"2025-10-29","end_date":"2025-10-29"})
        accepted = search([game, dict(game, home="두산"), dict(game,start="2025-10-28T00:00:00Z")])
        selected, = accepted["data"]["games"]
        self.assertEqual(selected["start"], "2025-10-29T18:30:00+09:00")
        self.assertEqual(selected["stadium_id"], "daejeon")
        self.assertEqual(selected["source_url"], url)
        self.assertEqual(self.http.call_args.kwargs["json"]["model"],"gpt-6.1-sol")
        self.assertEqual(search([game], sources=[])["error"]["code"], "SEARCH_UNVERIFIED")
        self.assertEqual(search([], "no_games")["error"]["code"], "NO_RESULT")

    def test_drive_missing_values_preserved(self):
        self.reply({"routes":[{"result_code":0,"summary":{"distance":840}}]})
        future = datetime.now(tools.KST) + timedelta(days=1)
        result = tools.call_tool("estimate_drive",{"game_id":"fixture","origin":[127,36],
                                 "destination":[128,37],"departure":future.isoformat()})
        self.assertIsNone(result["data"]["seconds"])
        self.assertEqual(result["data"]["meters"],840)
        self.assertEqual(self.http.call_args.kwargs["params"]["departure_time"],future.strftime("%Y%m%d%H%M"))

    def test_empty_places_and_rate_limiting(self):
        self.reply({"documents":[]})
        self.assertEqual(tools.call_tool("search_places",{"query":"식당"})["error"]["code"],"NO_RESULT")
        self.reply({"message":"fixture-key"},429)
        result = tools.call_tool("search_places",{"query":"식당"})
        self.assertEqual(result["error"]["code"],"RATE_LIMITED")
        self.assertNotIn("fixture-key",str(result))

    def test_forecast_time_and_values(self):
        at = (datetime.now(tools.KST)+timedelta(days=1)).replace(hour=17,minute=30)
        rows = [{"fcstDate":at.strftime("%Y%m%d"), "fcstTime":"1700", "category":k,"fcstValue":v}
                for k,v in {"TMP":"16","PTY":"1"}.items()]
        self.reply({"response":{"header":{"resultCode":"00"},"body":{"items":{"item":rows}}}})
        args = {"stadium_id":"daejeon","at":at.isoformat()}
        result = tools.call_tool("get_stadium_forecast",args)["data"]
        self.assertEqual(result["temperature"],16)
        self.assertEqual(result["precipitation_type"],"1")
        self.assertEqual(datetime.fromisoformat(result["at"]).minute,0)
        self.reply({"response":{"header":{"resultCode":"03"}}})
        self.assertEqual(tools.call_tool("get_stadium_forecast",args)["error"]["code"],"NO_RESULT")
        self.http.reset_mock()
        args["at"] = (at+timedelta(days=30)).isoformat()
        self.assertEqual(tools.call_tool("get_stadium_forecast",args)["error"]["code"],"FORECAST_UNAVAILABLE")
        self.http.assert_not_called()

    def test_gms_tool_schema_and_selected_arguments(self):
        self.reply({"choices":[{"message":{"tool_calls":[{"function":{"name":"search_places",
                   "arguments":'{"query":"대전역"}'}}]}}]})
        result = tools.gms_decide("대전역에서 출발",{"expected_tool":"search_places","tool_args":{"query":"대전역"}})
        self.assertEqual(result["data"]["tool_calls"],[{"name":"search_places","args":{"query":"대전역"}}])
        schemas = self.http.call_args.kwargs["json"]["tools"]
        self.assertEqual({x["function"]["name"] for x in schemas},set(tools.TOOLS))
        self.assertNotIn("fixture-key",str(result))


if __name__ == "__main__":
    unittest.main(verbosity=2)
