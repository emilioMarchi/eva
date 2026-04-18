import asyncio
import websockets
import sys

async def test():
    url = "ws://127.0.0.1:8000/ws/eva?session_id=test_session"
    print(f"🧪 Attempting handshake with {url}...")
    try:
        async with websockets.connect(url, open_timeout=20) as websocket:
            print("✅ Handshake SUCCESSFUL!")
            # Try to send a simple heartbeat or auth request to see if server responds
            await websocket.send('{"type": "ping"}')
            try:
                resp = await asyncio.wait_for(websocket.recv(), timeout=5)
                print(f"📩 Server responded: {resp}")
            except asyncio.TimeoutError:
                print("⚠️ Server did not respond to ping, but handshake was successful.")
    except Exception as e:
        print(f"❌ Handshake FAILED: {str(e)}")

if __name__ == "__main__":
    asyncio.run(test())