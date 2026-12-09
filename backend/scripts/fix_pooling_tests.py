"""One-off script: replace asyncio.get_event_loop().run_until_complete(...)
with a fresh-loop helper in tests/test_pooling.py, to fix the event-loop
conflict with pytest-asyncio.
"""
import re
from pathlib import Path

p = Path("tests/test_pooling.py")
src = p.read_text()

# Add the helper after the imports (after the `from app.tools.mcp_client import reset_seed_state` line).
helper = '''

# --------------------------------------------------------------------------
# Async helper — pytest-asyncio closes the event loop after the async tests
# run, so sync tests that need to call the async proposal generator must
# create their own loop instead of grabbing the (closed) default one.
# --------------------------------------------------------------------------

def _run_async(coro):
    import asyncio
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


'''

# Insert the helper before the first "# ---- Fixtures ----" marker.
marker = "# --------------------------------------------------------------------------\n# Fixtures"
assert marker in src, "marker not found"
src = src.replace(marker, helper + marker, 1)

# Replace every asyncio.get_event_loop().run_until_complete(  X  )
# with _run_async(  X  )
pattern = re.compile(r'asyncio\.get_event_loop\(\)\.run_until_complete\((.+?)\)', re.DOTALL)
src = pattern.sub(lambda m: f'_run_async({m.group(1)})', src)

p.write_text(src)
print("done; remaining get_event_loop:", src.count("get_event_loop"))
print("occurrences of _run_async:", src.count("_run_async("))
