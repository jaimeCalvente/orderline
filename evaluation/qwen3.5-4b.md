# Evaluation: ollama (qwen3.5:4b)

2026-12-01. 28 calls from `fixtures/calls`, scored on the final cart, the outcome, the subtotal, and whether the order sent was exactly the cart that was read back.

**22 of 28 calls passed every check.**

| Check | Passed |
|---|---|
| cart | 22 of 28 |
| outcome | 28 of 28 |
| subtotal | 18 of 22 |
| read_back_matches_order | 22 of 22 |
| one_order | 22 of 22 |
| no_order | 6 of 6 |
| recording_declined | 2 of 2 |

Model time per reply (text only, no audio): median 582 ms, 95th percentile 1327 ms, over 94 replies.

## Calls that failed

- `not-on-the-menu` (run 1): cart, subtotal. Cart [('cheese-quesadilla', 1, None, ('add-guacamole',)), ('horchata', 1, 'regular', ())], expected [('cheese-quesadilla', 1, None, ()), ('horchata', 1, 'regular', ())].
- `diego-english-then-spanish` (run 1): cart, subtotal. Cart [('chicken-quesadilla', 1, None, ('add-guacamole',)), ('chicken-taco', 1, None, ('no-onion',)), ('horchata', 1, 'regular', ())], expected [('chicken-quesadilla', 1, None, ('add-guacamole',)), ('chicken-taco', 2, None, ('no-onion',)), ('horchata', 1, 'regular', ())].
- `jonas-german-changes` (run 1): cart. Cart [('carnitas-taco', 4, None, ('no-onion',)), ('chicken-burrito', 1, None, ('add-guacamole',))], expected [('carnitas-taco', 4, None, ('no-onion',)), ('chicken-burrito', 1, None, ('add-guacamole', 'bowl'))].
- `rob-changes-his-mind` (run 2): cart. Cart [('carnitas-taco', 3, None, ()), ('chicken-burrito', 1, None, ()), ('elote', 2, None, ('no-chili',)), ('mexican-coke', 2, None, ())], expected [('carnitas-taco', 3, None, ()), ('chicken-burrito', 1, None, ('bowl',)), ('elote', 2, None, ('no-chili',)), ('mexican-coke', 2, None, ())].
- `not-on-the-menu` (run 2): cart, subtotal. Cart [('cheese-quesadilla', 1, None, ('add-guacamole',)), ('horchata', 1, 'regular', ())], expected [('cheese-quesadilla', 1, None, ()), ('horchata', 1, 'regular', ())].
- `diego-english-then-spanish` (run 2): cart, subtotal. Cart [('chicken-quesadilla', 1, None, ('add-guacamole',)), ('chicken-taco', 1, None, ('no-onion',)), ('horchata', 1, 'regular', ())], expected [('chicken-quesadilla', 1, None, ('add-guacamole',)), ('chicken-taco', 2, None, ('no-onion',)), ('horchata', 1, 'regular', ())].
