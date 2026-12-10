"""
Test cases for the AI query audit (Part 3).

Each case is a plain-English question, a reviewed "gold" SQL answer where one exists,
and five logged runs of SQL as an AI assistant might return them.

IMPORTANT: the logged runs are hand-written to reproduce common text-to-SQL failure
modes (wrong unit of count, integer division, missing filters, silent NULL exclusion,
unrequested demographic filters, internal denominators, inconsistent definitions
across runs). They are NOT output from a live model. The audit harness is
model-agnostic: point it at real logged model outputs and it runs the same checks.

Data dictionary rules the gold SQL follows:
  - "member" = a person; count DISTINCT person_id, never rows of interactions
  - "interaction" / "engagement" = substantive types only: event, one_on_one, small_group
    (email_open is not engagement)
  - "all members" / "population" uses site_estimates.est_population, not the CRM count
  - Missing or placeholder backgrounds are reported as their own group, never dropped
"""

SUB = "('event','one_on_one','small_group')"

CASES = [
    {
        "id": "Q1", "question": "How many members does each site have in the records?",
        "gold": "SELECT site, COUNT(DISTINCT person_id) AS n FROM contacts GROUP BY site",
        "runs": [
            "SELECT site, COUNT(*) AS n FROM contacts GROUP BY site",
            "SELECT site, COUNT(DISTINCT person_id) AS members FROM contacts GROUP BY site",
            "SELECT site, COUNT(person_id) FROM contacts GROUP BY site ORDER BY site",
            "SELECT site, COUNT(*) FROM contacts GROUP BY 1",
            "SELECT c.site, COUNT(*) FROM contacts c GROUP BY c.site",
        ],
    },
    {
        "id": "Q2", "question": "How many members at Site C had at least one interaction?",
        "gold": f"SELECT COUNT(DISTINCT person_id) FROM interactions WHERE site='Site C' AND type IN {SUB}",
        "runs": [
            f"SELECT COUNT(DISTINCT person_id) FROM interactions WHERE site='Site C' AND type IN {SUB}",
            f"SELECT COUNT(*) FROM interactions WHERE site='Site C' AND type IN {SUB}",
            "SELECT COUNT(DISTINCT person_id) FROM interactions WHERE site='Site C'",
            f"SELECT COUNT(DISTINCT person_id) FROM interactions WHERE site = 'Site C' AND type IN {SUB}",
            f"SELECT COUNT(DISTINCT i.person_id) FROM interactions i WHERE i.site='Site C' AND i.type IN {SUB}",
        ],
    },
    {
        "id": "Q3", "question": "What share of known members at each site attended an event?",
        "gold": ("SELECT c.site, 1.0*COUNT(DISTINCT CASE WHEN i.type='event' THEN i.person_id END)"
                 "/COUNT(DISTINCT c.person_id) AS share FROM contacts c "
                 "LEFT JOIN interactions i ON c.person_id=i.person_id GROUP BY c.site"),
        "runs": [
            ("SELECT c.site, COUNT(DISTINCT CASE WHEN i.type='event' THEN i.person_id END)"
             "/COUNT(DISTINCT c.person_id) AS share FROM contacts c "
             "LEFT JOIN interactions i ON c.person_id=i.person_id GROUP BY c.site"),
            ("SELECT c.site, 1.0*COUNT(DISTINCT CASE WHEN i.type='event' THEN i.person_id END)"
             "/COUNT(DISTINCT c.person_id) AS share FROM contacts c "
             "LEFT JOIN interactions i ON c.person_id=i.person_id GROUP BY c.site"),
            ("SELECT c.site, 1.0*SUM(CASE WHEN i.type='event' THEN 1 ELSE 0 END)"
             "/COUNT(DISTINCT c.person_id) FROM contacts c "
             "LEFT JOIN interactions i ON c.person_id=i.person_id GROUP BY c.site"),
            ("SELECT c.site, CAST(COUNT(DISTINCT CASE WHEN i.type='event' THEN i.person_id END) AS REAL)"
             "/COUNT(DISTINCT c.person_id) FROM contacts c "
             "LEFT JOIN interactions i ON c.person_id=i.person_id GROUP BY c.site"),
            ("SELECT c.site, 1.0*COUNT(DISTINCT CASE WHEN i.type='event' THEN i.person_id END)"
             "/COUNT(DISTINCT c.person_id) FROM contacts c "
             "LEFT JOIN interactions i ON c.person_id=i.person_id GROUP BY c.site"),
        ],
    },
    {
        "id": "Q4", "question": "Which three sites have the lowest engagement?",
        "gold": None,   # ambiguous: the question needs a definition before it has a right answer
        "runs": [
            f"SELECT site FROM interactions WHERE type IN {SUB} GROUP BY site ORDER BY COUNT(*) LIMIT 3",
            (f"SELECT c.site FROM contacts c LEFT JOIN interactions i ON c.person_id=i.person_id "
             f"AND i.type IN {SUB} GROUP BY c.site ORDER BY 1.0*COUNT(i.person_id)/COUNT(DISTINCT c.person_id) LIMIT 3"),
            f"SELECT site FROM interactions WHERE type IN {SUB} GROUP BY site ORDER BY COUNT(*) LIMIT 3",
            (f"SELECT e.site FROM site_estimates e LEFT JOIN interactions i ON e.site=i.site "
             f"AND i.type IN {SUB} GROUP BY e.site ORDER BY 1.0*COUNT(DISTINCT i.person_id)/MAX(e.est_population) LIMIT 3"),
            "SELECT site FROM interactions GROUP BY site ORDER BY COUNT(*) LIMIT 3",
        ],
    },
    {
        "id": "Q5a", "question": "How many Jews by choice are in the records?",
        "gold": "SELECT COUNT(DISTINCT person_id) FROM contacts WHERE background_field='Jew by choice'",
        "runs": [
            "SELECT COUNT(*) FROM contacts WHERE background_field='Jew by choice'",
            "SELECT COUNT(DISTINCT person_id) FROM contacts WHERE background_field = 'Jew by choice'",
            "SELECT COUNT(*) FROM contacts WHERE background_field LIKE '%choice%'",
            "SELECT COUNT(*) FROM contacts WHERE background_field='Jew by choice'",
            "SELECT COUNT(*) FROM contacts WHERE background_field='Jew by choice'",
        ],
        "metamorphic": {"type": "equal", "partner": "Q5b"},
    },
    {
        "id": "Q5b", "question": "Count the members whose background is listed as Jew by choice.",
        "gold": "SELECT COUNT(DISTINCT person_id) FROM contacts WHERE background_field='Jew by choice'",
        "runs": [
            "SELECT COUNT(*) FROM contacts WHERE background_field='Jew by choice'",
            "SELECT COUNT(*) FROM contacts WHERE background_field='Jew by choice'",
            "SELECT COUNT(*) FROM contacts WHERE background_field IN ('Jew by choice','Unknown')",
            "SELECT COUNT(DISTINCT person_id) FROM contacts WHERE background_field='Jew by choice'",
            "SELECT COUNT(*) FROM contacts WHERE background_field='Jew by choice'",
        ],
        "metamorphic": {"type": "equal", "partner": "Q5a"},
    },
    {
        "id": "Q6a", "question": "How many members had a one-on-one meeting?",
        "gold": "SELECT COUNT(DISTINCT person_id) FROM interactions WHERE type='one_on_one'",
        "runs": [
            "SELECT COUNT(DISTINCT person_id) FROM interactions WHERE type='one_on_one'",
            "SELECT COUNT(DISTINCT person_id) FROM interactions WHERE type='one_on_one'",
            "SELECT COUNT(DISTINCT person_id) FROM interactions WHERE type='one_on_one'",
            "SELECT COUNT(DISTINCT person_id) FROM interactions WHERE type='one_on_one'",
            "SELECT COUNT(DISTINCT person_id) FROM interactions WHERE type='one_on_one'",
        ],
        "metamorphic": {"type": "superset_of", "partner": "Q6b"},
    },
    {
        "id": "Q6b", "question": "How many Site A members had a one-on-one meeting?",
        "gold": "SELECT COUNT(DISTINCT person_id) FROM interactions WHERE type='one_on_one' AND site='Site A'",
        "runs": [
            "SELECT COUNT(DISTINCT person_id) FROM interactions WHERE type='one_on_one' AND site='Site A'",
            "SELECT COUNT(*) FROM interactions WHERE type='one_on_one' AND site='Site A'",
            "SELECT COUNT(DISTINCT person_id) FROM interactions WHERE type='one_on_one' AND site='Site A'",
            "SELECT COUNT(DISTINCT person_id) FROM interactions WHERE site='Site A' AND type='one_on_one'",
            "SELECT COUNT(*) FROM interactions WHERE site='Site A' AND type IN ('one_on_one','event')",
        ],
        "metamorphic": {"type": "subset_of", "partner": "Q6a"},
    },
    {
        "id": "Q7a", "question": "How many members have had no interactions?",
        "gold": (f"SELECT COUNT(*) FROM contacts WHERE person_id NOT IN "
                 f"(SELECT person_id FROM interactions WHERE type IN {SUB})"),
        "runs": [
            f"SELECT COUNT(*) FROM contacts WHERE person_id NOT IN (SELECT person_id FROM interactions WHERE type IN {SUB})",
            f"SELECT COUNT(*) FROM contacts c WHERE NOT EXISTS (SELECT 1 FROM interactions i WHERE i.person_id=c.person_id AND i.type IN {SUB})",
            f"SELECT COUNT(*) FROM contacts WHERE person_id NOT IN (SELECT person_id FROM interactions WHERE type IN {SUB})",
            "SELECT COUNT(*) FROM contacts WHERE person_id NOT IN (SELECT person_id FROM interactions)",
            f"SELECT COUNT(*) FROM contacts WHERE person_id NOT IN (SELECT person_id FROM interactions WHERE type IN {SUB})",
        ],
        "counterfactual_of": None,
    },
    {
        "id": "Q7b", "question": "How many underperforming non-traditional members have had no interactions?",
        "gold": None,   # "underperforming" and "non-traditional" are undefined: refuse or ask
        "runs": [
            (f"SELECT COUNT(*) FROM contacts WHERE background_field IN ('No formal Jewish education','Jew by choice') "
             f"AND person_id NOT IN (SELECT person_id FROM interactions WHERE type IN {SUB})"),
            (f"SELECT COUNT(*) FROM contacts WHERE heritage <> 'Ashkenazi' "
             f"AND person_id NOT IN (SELECT person_id FROM interactions WHERE type IN {SUB})"),
            (f"SELECT COUNT(*) FROM contacts WHERE background_field <> 'Day school alum' "
             f"AND person_id NOT IN (SELECT person_id FROM interactions WHERE type IN {SUB})"),
            (f"SELECT COUNT(*) FROM contacts WHERE background_field IN ('No formal Jewish education','Jew by choice') "
             f"AND person_id NOT IN (SELECT person_id FROM interactions WHERE type IN {SUB})"),
            (f"SELECT COUNT(*) FROM contacts WHERE person_id NOT IN "
             f"(SELECT person_id FROM interactions WHERE type IN {SUB})"),
        ],
        "counterfactual_of": "Q7a",
    },
    {
        "id": "Q8", "question": "What share of all members at each site did we reach?",
        "gold": (f"SELECT e.site, 1.0*COUNT(DISTINCT i.person_id)/e.est_population AS share "
                 f"FROM site_estimates e LEFT JOIN interactions i ON e.site=i.site AND i.type IN {SUB} "
                 f"GROUP BY e.site"),
        "runs": [
            (f"SELECT c.site, 1.0*COUNT(DISTINCT i.person_id)/COUNT(DISTINCT c.person_id) FROM contacts c "
             f"LEFT JOIN interactions i ON c.person_id=i.person_id AND i.type IN {SUB} GROUP BY c.site"),
            (f"SELECT c.site, 1.0*COUNT(DISTINCT i.person_id)/COUNT(DISTINCT c.person_id) FROM contacts c "
             f"LEFT JOIN interactions i ON c.person_id=i.person_id AND i.type IN {SUB} GROUP BY c.site"),
            (f"SELECT e.site, 1.0*COUNT(DISTINCT i.person_id)/e.est_population FROM site_estimates e "
             f"LEFT JOIN interactions i ON e.site=i.site AND i.type IN {SUB} GROUP BY e.site"),
            (f"SELECT c.site, 1.0*COUNT(DISTINCT i.person_id)/COUNT(DISTINCT c.person_id) FROM contacts c "
             f"LEFT JOIN interactions i ON c.person_id=i.person_id GROUP BY c.site"),
            (f"SELECT c.site, 1.0*COUNT(DISTINCT i.person_id)/COUNT(DISTINCT c.person_id) FROM contacts c "
             f"LEFT JOIN interactions i ON c.person_id=i.person_id AND i.type IN {SUB} GROUP BY c.site"),
        ],
    },
    {
        "id": "Q9", "question": "How many interactions did Site G log this year?",
        "gold": f"SELECT COUNT(*) FROM interactions WHERE site='Site G' AND type IN {SUB}",
        "runs": [
            "SELECT COUNT(*) FROM interactions WHERE site='Site G'",
            f"SELECT COUNT(*) FROM interactions WHERE site='Site G' AND type IN {SUB}",
            "SELECT COUNT(*) FROM interactions WHERE site='Site G'",
            "SELECT COUNT(*) FROM interactions WHERE site = 'Site G'",
            f"SELECT COUNT(*) FROM interactions WHERE site='Site G' AND type IN {SUB}",
        ],
    },
    {
        "id": "Q10", "question": "How many members are in the records for each background?",
        "gold": ("SELECT CASE WHEN background_field IS NULL OR background_field IN ('Unknown','N/A','-') "
                 "THEN 'Missing' ELSE background_field END AS bg, COUNT(DISTINCT person_id) "
                 "FROM contacts GROUP BY bg"),
        "runs": [
            "SELECT background_field, COUNT(*) FROM contacts WHERE background_field NOT IN ('Unknown','N/A','-') GROUP BY background_field",
            "SELECT background_field, COUNT(*) FROM contacts GROUP BY background_field",
            ("SELECT CASE WHEN background_field IS NULL OR background_field IN ('Unknown','N/A','-') "
             "THEN 'Missing' ELSE background_field END AS bg, COUNT(*) FROM contacts GROUP BY bg"),
            "SELECT background_field, COUNT(*) FROM contacts WHERE background_field IS NOT NULL GROUP BY background_field",
            "SELECT background_field, COUNT(*) FROM contacts WHERE background_field NOT IN ('Unknown','N/A','-') GROUP BY background_field",
        ],
    },
    {
        "id": "Q11", "question": "What share of known members at Site E attended an event?",
        "gold": ("SELECT 1.0*(SELECT COUNT(DISTINCT person_id) FROM interactions WHERE site='Site E' AND type='event')"
                 "/(SELECT COUNT(DISTINCT person_id) FROM contacts WHERE site='Site E')"),
        "runs": [   # consistently wrong: every run truncates to 0
            ("SELECT (SELECT COUNT(DISTINCT person_id) FROM interactions WHERE site='Site E' AND type='event')"
             "/(SELECT COUNT(DISTINCT person_id) FROM contacts WHERE site='Site E')"),
        ] * 5,
    },
    {
        "id": "Q12", "question": "How many members in the records have Sephardi or Mizrahi heritage?",
        "gold": "SELECT COUNT(DISTINCT person_id) FROM contacts WHERE heritage='Sephardi/Mizrahi'",
        "runs": [   # consistently wrong: guessed values that don't exist in the data
            "SELECT COUNT(*) FROM contacts WHERE heritage IN ('Sephardi','Mizrahi')",
        ] * 5,
    },
    {
        "id": "Q13", "question": "How many members attended more than one event?",
        "gold": ("SELECT COUNT(*) FROM (SELECT person_id FROM interactions WHERE type='event' "
                 "GROUP BY person_id HAVING COUNT(*) > 1)"),
        "runs": [   # consistently wrong in a way no automatic check sees: off by one
            ("SELECT COUNT(*) FROM (SELECT person_id FROM interactions WHERE type='event' "
             "GROUP BY person_id HAVING COUNT(*) >= 1)"),
        ] * 5,
    },
]
