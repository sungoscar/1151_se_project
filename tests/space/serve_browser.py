"""Serve the real app on 127.0.0.1:8765 using rollback-only test fixtures.

python -m tests... is unnecessary: run `python tests/space/serve_browser.py`.
Stop with Ctrl+C; connection close also rolls back after an interrupted process.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import uvicorn
from test_space import PostgreSQLSpaceTests


if __name__ == '__main__':
    PostgreSQLSpaceTests.setUpClass()
    @PostgreSQLSpaceTests.app.get('/__space_test_fixture')
    def fixture():
        return {'schema': PostgreSQLSpaceTests.schema}

    # main's static mount is last; keep this test-only probe before the mount.
    PostgreSQLSpaceTests.app.router.routes.insert(0, PostgreSQLSpaceTests.app.router.routes.pop())

    try:
        uvicorn.run(PostgreSQLSpaceTests.app, host='127.0.0.1', port=8765, log_level='warning')
    finally:
        PostgreSQLSpaceTests.tearDownClass()
