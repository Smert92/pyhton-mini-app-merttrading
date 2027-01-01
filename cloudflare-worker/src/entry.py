import json

from workers import Response, WorkerEntrypoint


class Default(WorkerEntrypoint):
    async def fetch(self, request):
        path = str(request.url).split("?", 1)[0].rstrip("/").split("/")[-1]
        headers = {
            "content-type": "application/json; charset=utf-8",
            "access-control-allow-origin": "*",
            "cache-control": "no-store",
        }

        if path == "health":
            return Response(json.dumps({"ok": True}), headers=headers)

        keys = {"bot": "bot_wallet", "news": "news_archive"}
        key = keys.get(path)
        if key is None:
            return Response(
                json.dumps({"error": "Not found"}),
                status=404,
                headers=headers,
            )

        value = await self.env.BOT_KV.get(key)
        if value is None:
            return Response(
                json.dumps({"error": f"{key} is not available yet"}),
                status=503,
                headers=headers,
            )

        return Response(value, headers=headers)
