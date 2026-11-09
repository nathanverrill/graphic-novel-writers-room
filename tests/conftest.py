"""pytest setup.

The older tests (test_intake.py, test_desks.py ...) are scripts: they run their checks when
imported and patch modules for the whole process, so they can't share one. pytest doesn't
import them; tests/test_scripts.py runs each in its own python, as before.
"""
SCRIPTS = ["test_artcheck.py", "test_desks.py", "test_evalset.py", "test_intake.py",
           "test_production.py", "test_prompts.py"]
collect_ignore = SCRIPTS + ["dryrun_intake.py", "mock_openai.py"]
