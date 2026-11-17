# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Stage 1 of the boss's phone sign-in (PHONE_SIGNIN_PLAN.md): a separate test program
that proves an Android phone can approve with a passkey over the shop Wi-Fi, with no
internet. It is not part of the app and never touches the shop's records: it keeps its
own certificate, phones, test password and log in a folder of its own.

    python -m phone_signin_test            (Mac: venv/bin/python, Windows: venv\\Scripts\\python)
"""
