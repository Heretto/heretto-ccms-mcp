"""User stories run by real agents on the end-to-end corpus.

Each story module defines ``STORY``: a realistic trigger (a ticket, a support
case, a Slack thread, an email), the corpus copies it needs, an overlay that
plants problems before loading, optional setup in Heretto, and a grader. See
docs/internal/launch-test-plan.md and README.md in this folder.
"""
