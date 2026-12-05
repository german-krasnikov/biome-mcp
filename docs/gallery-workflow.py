"""Small developer checks around the example FastMCP tool and shared CLI."""
import argparse
from pathlib import Path
import runpy

from biome_mcp.cli.provider import MCPToolProvider

server = runpy.run_path(str(Path(__file__).with_name("gallery-example.py")))["server"]
provider = MCPToolProvider(server)
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("task", choices=["schema", "test", "invalid"])
task = parser.parse_args().task
if task == "schema":
    tool = provider.get_tool("frame_count")
    assert tool is not None
    schema = tool["input_schema"]
    assert set(schema["required"]) == {"seconds", "fps"}
    assert all(schema["properties"][name]["type"] == "integer" for name in schema["required"])
    print("frame_count requires two integer inputs: seconds and fps.")
elif task == "test":
    cases = [(12, 24, 288), (2, 60, 120), (0, 24, 0)]
    for seconds, fps, expected in cases:
        reply = provider.call_tool_sync("frame_count", {"seconds": seconds, "fps": fps})
        assert reply.text == str(expected), reply
        print(f"{seconds} s at {fps} fps → {expected} frames")
    print("3/3 tool checks passed.")
else:
    reply = provider.call_tool_sync("frame_count", {"seconds": "twelve", "fps": 24})
    assert reply.error_code == "invalid_arguments" and "\nseconds\n" in reply.text, reply
    print("Input rejected: seconds must be an integer. No frame count was returned.")
