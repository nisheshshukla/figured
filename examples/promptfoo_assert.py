"""figured as a promptfoo assertion: the whole file. See docs/evals.md.

In promptfooconfig.yaml:

    tests:
      - vars:
          rows: [{"state": "CA", "population": 39346023}]
        assert:
          - type: python
            value: file://examples/promptfoo_assert.py
"""

from figured.promptfoo import get_assert

__all__ = ["get_assert"]
