"""Which value wins: the real environment, then this checkout's .env, then the keys file in the home folder."""
import os
import pathlib
import shutil
import subprocess
import sys

CONFIG = pathlib.Path(__file__).resolve().parent.parent / "signoff" / "config.py"


def _run(tmp_path, code, **extra):
    """A copy of config.py in an empty checkout, with its own home folder, so no real file is read."""
    (tmp_path / "checkout" / "signoff").mkdir(parents=True, exist_ok=True)
    (tmp_path / "home" / ".config").mkdir(parents=True, exist_ok=True)
    shutil.copy(CONFIG, tmp_path / "checkout" / "signoff" / "config.py")
    env = {"PATH": os.environ["PATH"], "HOME": str(tmp_path / "home"), **extra}
    done = subprocess.run([sys.executable, "-c", "from signoff import config\n" + code], cwd=tmp_path / "checkout", env=env,
                          capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    return done.stdout.split()


def test_a_variable_set_for_the_command_wins_over_both_files(tmp_path):
    _run(tmp_path, "")
    (tmp_path / "home" / ".config" / "tokensand.env").write_text("SIGNOFF_MODE=live\nONLY_HOME=home\nBOTH=home\nSWITCHED_OFF=home\n")
    show = "print(config.mode(), config.env('BOTH'), config.env('ONLY_HOME'), config.env('SWITCHED_OFF', 'off'), config.env('MISSING', 'none'), config.mode())"
    assert _run(tmp_path, show, SIGNOFF_MODE="replay", SWITCHED_OFF="") == ["replay", "home", "home", "off", "none", "replay"]
    (tmp_path / "checkout" / ".env").write_text("SIGNOFF_MODE=live\nBOTH=checkout\nONLY_HOME=\n")
    assert _run(tmp_path, show, SIGNOFF_MODE="replay", SWITCHED_OFF="") == ["replay", "checkout", "home", "off", "none", "replay"]
    assert _run(tmp_path, show)[:2] == ["live", "checkout"]


def test_a_key_added_while_running_is_found_and_changes_nothing_else(tmp_path):
    _run(tmp_path, "")
    (tmp_path / "checkout" / ".env").write_text("BOTH=checkout\n")
    code = ("import os\nconfig.KEYS_FILE.write_text('BOTH=home\\nADDED=yes\\nSIGNOFF_MODE=live\\n')\n"
            "print(config.env('ADDED'), config.env('BOTH'), os.environ['SIGNOFF_MODE'])")
    assert _run(tmp_path, code, SIGNOFF_MODE="replay") == ["yes", "checkout", "replay"]
