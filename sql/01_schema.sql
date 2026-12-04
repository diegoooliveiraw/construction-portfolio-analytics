-- Construction Project Portfolio Analytics
-- Schema definition (PostgreSQL)

CREATE TABLE contractors (
    contractor_id  SERIAL PRIMARY KEY,
    name           VARCHAR(120) NOT NULL UNIQUE,
    specialty      VARCHAR(60)  NOT NULL
);

CREATE TABLE projects (
    project_id     SERIAL PRIMARY KEY,
    name           VARCHAR(150) NOT NULL,
    project_type   VARCHAR(40)  NOT NULL,
    city           VARCHAR(80)  NOT NULL,
    state          CHAR(2)      NOT NULL,
    budget         NUMERIC(14,2) NOT NULL CHECK (budget > 0),
    planned_start  DATE NOT NULL,
    planned_end    DATE NOT NULL,
    actual_start   DATE,
    actual_end     DATE,
    status         VARCHAR(20) NOT NULL
                   CHECK (status IN ('planned','in_progress','completed','cancelled')),
    CHECK (planned_end > planned_start),
    CHECK (actual_end IS NULL OR actual_start IS NULL OR actual_end >= actual_start)
);

CREATE TABLE project_contractors (
    project_id     INT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
    contractor_id  INT NOT NULL REFERENCES contractors(contractor_id),
    role           VARCHAR(60) NOT NULL,
    PRIMARY KEY (project_id, contractor_id, role)
);

CREATE TABLE milestones (
    milestone_id   SERIAL PRIMARY KEY,
    project_id     INT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
    name           VARCHAR(100) NOT NULL,
    planned_date   DATE NOT NULL,
    actual_date    DATE
);

CREATE TABLE costs (
    cost_id         SERIAL PRIMARY KEY,
    project_id      INT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
    category        VARCHAR(40) NOT NULL,
    planned_amount  NUMERIC(14,2) NOT NULL CHECK (planned_amount >= 0),
    actual_amount   NUMERIC(14,2) NOT NULL CHECK (actual_amount >= 0),
    cost_date       DATE NOT NULL
);

CREATE TABLE risks (
    risk_id        SERIAL PRIMARY KEY,
    project_id     INT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
    category       VARCHAR(40) NOT NULL,
    probability    NUMERIC(3,2) NOT NULL CHECK (probability BETWEEN 0 AND 1),
    impact_level   SMALLINT NOT NULL CHECK (impact_level BETWEEN 1 AND 5),
    occurred       BOOLEAN NOT NULL DEFAULT FALSE,
    cost_impact    NUMERIC(14,2) NOT NULL DEFAULT 0 CHECK (cost_impact >= 0)
);

-- Indexes on foreign keys used heavily in JOINs
CREATE INDEX idx_milestones_project ON milestones(project_id);
CREATE INDEX idx_costs_project      ON costs(project_id);
CREATE INDEX idx_risks_project      ON risks(project_id);