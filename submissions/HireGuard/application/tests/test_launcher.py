from unittest.mock import patch

import pytest

from hireguard import run


@pytest.mark.parametrize("is_hireguard, expected_exit", [(True, 0), (False, 1)])
def test_busy_port_skips_app_startup(is_hireguard, expected_exit, capsys):
    with (
        patch.object(run.socket, "socket") as socket_factory,
        patch.object(run, "_is_hireguard_running", return_value=is_hireguard),
        patch.object(run.uvicorn, "Server") as server,
    ):
        listener = socket_factory.return_value.__enter__.return_value
        listener.bind.side_effect = OSError("port is in use")

        assert run.main() == expected_exit
        server.assert_not_called()
    output = capsys.readouterr()
    if is_hireguard:
        assert "already running" in output.out
    else:
        assert "Could not start" in output.err


def test_launcher_passes_bound_socket_to_server():
    with (
        patch.object(run.socket, "socket") as socket_factory,
        patch.object(run, "load_dotenv"),
        patch.object(run.os, "environ", {}),
        patch.object(run.uvicorn, "Server") as server_factory,
    ):
        listener = socket_factory.return_value.__enter__.return_value
        started_server = server_factory.return_value
        started_server.started = True

        assert run.main() == 0
        listener.bind.assert_called_once_with((run.HOST, run.PORT))
        started_server.run.assert_called_once_with(sockets=[listener])
