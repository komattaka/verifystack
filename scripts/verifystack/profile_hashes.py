"""sha256 of every shipped ``profiles/<harness>.yaml`` (line endings normalised to LF).

``vs verdict check`` refuses an installed kit default whose hash differs (design v0.7 §6): the
installed copy lives in the repository, and an edit to it would otherwise raise verifier strength.
``scripts/validate_kit.py`` checks that this table matches the files; when a profile changes on
purpose, copy the line it prints. Generated, not hand-edited.
"""

PROFILE_SHA256 = {
    "antigravity": "68e589454d3cfc8fe6f53c8a6b9db19296d54037681cedfa958acb0b05e284ef",
    "claude-code": "cd8dab53b2a38c3fb5749730afe73e42ac633cb942e35e881fac154bba7f612d",
    "codex": "f4e48346dad6bd3c7b760b5fdbb503b8335bacec75616c3b01e17d9dc3ebacc5",
    "generic": "dfcc318c3836f59a1c60a485e85ecdbe0217354ee1e24a3c129caeb81d45ac7c",
    "grok-build": "969bb5693070c151847b24a967e476563c31a77c193a234ff639db8fa830682b",
}
