# Builds the weekly usage report from raw counter rows.
=begin
This block documents the rollup contract. A rollup row mentions its
source counter with a # prefix, like #daily_hits, and the closing
marker word =end may appear mid-line in prose without ending anything.
Lines here beginning with def or class are documentation, not code:
def phantom_from_docs would be a reader defect if it ever minted.
=end
class ReportBuilder
  TITLE = "usage report # not a comment, part of the string"

  def initialize(rows)
    @rows = rows
  end

  # Renders the report body; the heredoc below carries SQL whose
  # comment markers must never leak into Ruby's own comment scan.
  def render_sql
    query = <<~SQL
      -- aggregate the week
      SELECT day, SUM(hits) AS hits -- inline note
      FROM counters # this hash is SQL text, not a Ruby comment
      WHERE day >= :start
      GROUP BY day
    SQL
    query
  end

  def total
    @rows.sum { |r| r.fetch("hits", 0) }
  end
end
