
BEGIN;

CREATE TABLE IF NOT EXISTS runs (

    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    problem TEXT NOT NULL,

    status VARCHAR(30) NOT NULL DEFAULT 'running',

    model_name VARCHAR(100) NOT NULL,

    message TEXT NOT NULL DEFAULT '',

    max_repairs INTEGER NOT NULL DEFAULT 3
        CHECK (max_repairs >= 0),

    patience INTEGER NOT NULL DEFAULT 2
        CHECK (patience > 0),

    execution_time DOUBLE PRECISION
        CHECK (execution_time >= 0),

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    finished_at TIMESTAMPTZ,

    CHECK (
        status IN (
            'running',
            'accepted',
            'max_attempts',
            'system_error',
            'rejected',
            'stalled',
            'tests_rejected'
        )
    ),

    CHECK (
        finished_at IS NULL
        OR finished_at >= created_at
    )
);


CREATE TABLE IF NOT EXISTS agent_jobs (
    id UUID PRIMARY KEY,
    problem TEXT NOT NULL,
    num_tests INTEGER NOT NULL,
    status VARCHAR(24) NOT NULL,
    review JSONB,
    decision BOOLEAN,
    result JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_agent_jobs_status ON agent_jobs(status);

CREATE TABLE IF NOT EXISTS run_usage (
    run_id UUID PRIMARY KEY REFERENCES runs(id) ON DELETE CASCADE,
    usage JSONB NOT NULL
);

CREATE TABLE IF NOT EXISTS attempts (

    run_id UUID NOT NULL,

    attempt_number INTEGER NOT NULL
        CHECK (attempt_number > 0),

    code TEXT NOT NULL,

    error TEXT NOT NULL DEFAULT '',

    score DOUBLE PRECISION
        CHECK (score BETWEEN 0 AND 100),

    generation_time DOUBLE PRECISION NOT NULL DEFAULT 0
        CHECK (generation_time >= 0),

    evaluation_time DOUBLE PRECISION NOT NULL DEFAULT 0
        CHECK (evaluation_time >= 0),

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    PRIMARY KEY (run_id, attempt_number),

    FOREIGN KEY (run_id)
        REFERENCES runs(id)
        ON DELETE CASCADE
);


CREATE TABLE IF NOT EXISTS test_cases (

    run_id UUID NOT NULL,

    test_number INTEGER NOT NULL
        CHECK (test_number > 0),

    name TEXT NOT NULL DEFAULT '',

    input_data TEXT NOT NULL,

    expected_output TEXT NOT NULL,

    PRIMARY KEY (run_id, test_number),

    FOREIGN KEY (run_id)
        REFERENCES runs(id)
        ON DELETE CASCADE
);


CREATE TABLE IF NOT EXISTS test_results (

    run_id UUID NOT NULL,

    attempt_number INTEGER NOT NULL,

    test_number INTEGER NOT NULL,

    verdict VARCHAR(30) NOT NULL,

    execution_status VARCHAR(30) NOT NULL,

    stdout TEXT NOT NULL DEFAULT '',

    stderr TEXT NOT NULL DEFAULT '',

    exit_code INTEGER,

    execution_time DOUBLE PRECISION NOT NULL DEFAULT 0
        CHECK (execution_time >= 0),

    PRIMARY KEY (
        run_id,
        attempt_number,
        test_number
    ),

    FOREIGN KEY (run_id, attempt_number)
        REFERENCES attempts(run_id, attempt_number)
        ON DELETE CASCADE,

    FOREIGN KEY (run_id, test_number)
        REFERENCES test_cases(run_id, test_number)
        ON DELETE CASCADE,

    CHECK (
        verdict IN (
            'accepted',
            'wrong_answer',
            'runtime_error',
            'time_limit_exceeded',
            'output_limit_exceeded',
            'system_error'
        )
    ),

    CHECK (
        execution_status IN (
            'success',
            'runtime_error',
            'timeout',
            'output_limit_exceeded',
            'system_error'
        )
    )
);


CREATE INDEX IF NOT EXISTS idx_runs_created_at
    ON runs(created_at DESC);


CREATE INDEX IF NOT EXISTS idx_runs_status_created_at
    ON runs(status, created_at DESC);


CREATE INDEX IF NOT EXISTS idx_test_results_case
    ON test_results(run_id, test_number);

COMMIT;
