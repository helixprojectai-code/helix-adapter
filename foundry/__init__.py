# Copyright 2026 Helix AI Innovations Inc.
# SPDX-License-Identifier: Apache-2.0
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.

"""Foundry — Cedar-routed multi-model inference pool.

WHY THIS FILE EXISTS (2026-11-05)

Without it, `foundry/` was a *namespace* package and `foundry/foundry.py` was a *module* with the
same top-level name. `import foundry` therefore resolved two different ways depending on the
order things were imported, and both resolutions were wrong for somebody:

  * the namespace package has no `app`, so `import foundry` then `foundry.app` failed;
  * the module shadowed the package, so `from foundry.units import ...` failed with
    `ModuleNotFoundError: No module named 'foundry.units'; 'foundry' is not a package`.

CI runs `pytest tests/` from the repo root, where the repo root is NOT on `sys.path` — so that
collection error was the CI result, not a local anomaly. `python -m pytest` masked it, because
`-m` puts the current directory on the path.

This module is deliberately EMPTY of imports. `foundry/foundry.py` reads deployment configuration
at import time, so importing it from here would make `import foundry` a side effect. Importing
this package must stay free.
"""
