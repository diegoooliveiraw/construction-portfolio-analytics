-- =====================================================================
-- Construction Project Portfolio Analytics
-- Analysis queries (PostgreSQL)
--
-- Conventions
--   * "Delay" = actual_end - planned_end, in days (completed projects only).
--   * "Cost overrun" = (total actual cost - budget) / budget, in %.
--   * Only COMPLETED projects are used for delay/overrun: projects still in
--     progress have partial costs and no final end date yet, and cancelled
--     projects never reached a normal finish.
-- =====================================================================


-- ---------------------------------------------------------------------
-- Q1. Which projects exceeded their budget, and by how much?
-- ---------------------------------------------------------------------

-- Q1a. Ranking of the 20 worst overruns
WITH project_costs AS (
    SELECT project_id, SUM(actual_amount) AS total_actual
    FROM costs
    GROUP BY project_id
)
SELECT p.project_id,
       p.name,
       p.project_type,
       p.budget,
       pc.total_actual,
       ROUND(100.0 * (pc.total_actual - p.budget) / p.budget, 1) AS overrun_pct
FROM projects p
JOIN project_costs pc USING (project_id)
WHERE p.status = 'completed'
  AND pc.total_actual > p.budget
ORDER BY overrun_pct DESC
LIMIT 20;

-- Q1b. Big picture: how many completed projects went over budget?
WITH project_costs AS (
    SELECT project_id, SUM(actual_amount) AS total_actual
    FROM costs
    GROUP BY project_id
)
SELECT COUNT(*)                                                     AS completed_projects,
       COUNT(*) FILTER (WHERE pc.total_actual > p.budget)           AS over_budget,
       ROUND(100.0 * COUNT(*) FILTER (WHERE pc.total_actual > p.budget)
             / COUNT(*), 1)                                         AS pct_over_budget,
       ROUND(AVG(100.0 * (pc.total_actual - p.budget) / p.budget), 1) AS avg_overrun_pct
FROM projects p
JOIN project_costs pc USING (project_id)
WHERE p.status = 'completed';


-- ---------------------------------------------------------------------
-- Q2. What is the average delay by project type and by city?
-- ---------------------------------------------------------------------

-- Q2a. By project type
SELECT project_type,
       COUNT(*)                                                AS n_projects,
       ROUND(AVG(actual_end - planned_end), 1)                 AS avg_delay_days,
       ROUND(100.0 * COUNT(*) FILTER (WHERE actual_end > planned_end)
             / COUNT(*), 1)                                    AS pct_finished_late
FROM projects
WHERE status = 'completed'
GROUP BY project_type
ORDER BY avg_delay_days DESC;

-- Q2b. By city (only cities with at least 10 completed projects)
SELECT city,
       state,
       COUNT(*)                                AS n_projects,
       ROUND(AVG(actual_end - planned_end), 1) AS avg_delay_days
FROM projects
WHERE status = 'completed'
GROUP BY city, state
HAVING COUNT(*) >= 10
ORDER BY avg_delay_days DESC;


-- ---------------------------------------------------------------------
-- Q3. Which main contractors concentrate delays and overruns?
-- ---------------------------------------------------------------------
WITH project_metrics AS (
    SELECT p.project_id,
           (p.actual_end - p.planned_end)                            AS delay_days,
           100.0 * (SUM(c.actual_amount) - p.budget) / p.budget      AS overrun_pct
    FROM projects p
    JOIN costs c ON c.project_id = p.project_id
    WHERE p.status = 'completed'
    GROUP BY p.project_id, p.budget, p.actual_end, p.planned_end
)
SELECT k.contractor_id,
       k.name,
       COUNT(*)                         AS n_projects,
       ROUND(AVG(m.delay_days), 1)      AS avg_delay_days,
       ROUND(AVG(m.overrun_pct), 1)     AS avg_overrun_pct,
       RANK() OVER (ORDER BY AVG(m.overrun_pct) DESC) AS overrun_rank
FROM project_metrics m
JOIN project_contractors pc
  ON pc.project_id = m.project_id AND pc.role = 'main_contractor'
JOIN contractors k ON k.contractor_id = pc.contractor_id
GROUP BY k.contractor_id, k.name
HAVING COUNT(*) >= 5
ORDER BY avg_overrun_pct DESC;


-- ---------------------------------------------------------------------
-- Q4. How does cumulative cost evolve over time? (window functions)
-- ---------------------------------------------------------------------

-- Q4a. Planned vs actual cumulative cost of one project (id 19 as an example)
WITH monthly AS (
    SELECT project_id,
           DATE_TRUNC('month', cost_date)::DATE AS month,
           SUM(planned_amount)                  AS planned,
           SUM(actual_amount)                   AS actual
    FROM costs
    WHERE project_id = 19
    GROUP BY project_id, DATE_TRUNC('month', cost_date)
)
SELECT month,
       planned,
       actual,
       SUM(planned) OVER w AS cum_planned,
       SUM(actual)  OVER w AS cum_actual,
       ROUND(100.0 * (SUM(actual) OVER w - SUM(planned) OVER w)
             / NULLIF(SUM(planned) OVER w, 0), 1) AS cum_variance_pct
FROM monthly
WINDOW w AS (PARTITION BY project_id ORDER BY month)
ORDER BY month;

-- Q4b. Month-over-month change in total portfolio spending (LAG)
WITH monthly_total AS (
    SELECT DATE_TRUNC('month', cost_date)::DATE AS month,
           SUM(actual_amount)                   AS actual
    FROM costs
    GROUP BY DATE_TRUNC('month', cost_date)
)
SELECT month,
       actual,
       LAG(actual) OVER (ORDER BY month) AS previous_month,
       ROUND(100.0 * (actual - LAG(actual) OVER (ORDER BY month))
             / NULLIF(LAG(actual) OVER (ORDER BY month), 0), 1) AS mom_change_pct
FROM monthly_total
ORDER BY month;


-- ---------------------------------------------------------------------
-- Q5. Which risk categories happen most and cost most?
-- ---------------------------------------------------------------------
SELECT category,
       COUNT(*)                                              AS n_risks,
       COUNT(*) FILTER (WHERE occurred)                      AS n_occurred,
       ROUND(100.0 * COUNT(*) FILTER (WHERE occurred) / COUNT(*), 1) AS observed_rate_pct,
       ROUND(100.0 * AVG(probability), 1)                    AS estimated_prob_pct,
       ROUND(SUM(cost_impact), 0)                            AS total_cost_impact,
       RANK() OVER (ORDER BY SUM(cost_impact) DESC)          AS cost_rank
FROM risks
GROUP BY category
ORDER BY total_cost_impact DESC;


-- ---------------------------------------------------------------------
-- Q6. Does project size relate to delay?
-- ---------------------------------------------------------------------

-- Q6a. Size quartiles WITHIN each project type (so a big house is compared
--      with other houses, not with a highway)
WITH completed AS (
    SELECT project_id,
           project_type,
           budget,
           (actual_end - planned_end) AS delay_days,
           NTILE(4) OVER (PARTITION BY project_type ORDER BY budget) AS size_quartile
    FROM projects
    WHERE status = 'completed'
)
SELECT size_quartile,
       COUNT(*)                        AS n_projects,
       ROUND(AVG(delay_days), 1)       AS avg_delay_days
FROM completed
GROUP BY size_quartile
ORDER BY size_quartile;

-- Q6b. Overall correlation between budget and delay (-1 to 1)
SELECT ROUND(CORR(budget, actual_end - planned_end)::NUMERIC, 2) AS corr_budget_delay
FROM projects
WHERE status = 'completed';