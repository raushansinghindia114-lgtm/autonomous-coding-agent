
BEGIN;


INSERT INTO runs (
    problem,
    status,
    model_name
)
VALUES (
    'Read two integers and print their sum.',
    'accepted',
    'demo-model'
)
RETURNING id AS run_id
\gset


INSERT INTO test_cases (
    run_id,
    test_number,
    name,
    input_data,
    expected_output
)
VALUES
    (
        :'run_id',
        1,
        'Positive',
        '10 20',
        '30'
    ),
    (
        :'run_id',
        2,
        'Negative',
        '-10 5',
        '-5'
    );


INSERT INTO attempts (
    run_id,
    attempt_number,
    code,
    score,
    generation_time,
    evaluation_time
)
VALUES
    (
        :'run_id',
        1,
        E'a,b=map(int,input().split())\nprint(abs(a+b))',
        50.0,
        2.1,
        3.2
    ),
    (
        :'run_id',
        2,
        E'a,b=map(int,input().split())\nprint(a+b)',
        100.0,
        2.4,
        3.1
    );


INSERT INTO test_results (
    run_id,
    attempt_number,
    test_number,
    verdict,
    execution_status,
    stdout,
    exit_code
)
VALUES
    (:'run_id', 1, 1, 'accepted', 'success', '30', 0),

    (:'run_id', 1, 2, 'wrong_answer', 'success', '5', 0),

    (:'run_id', 2, 1, 'accepted', 'success', '30', 0),

    (:'run_id', 2, 2, 'accepted', 'success', '-5', 0);


UPDATE runs
SET
    finished_at = NOW(),
    execution_time = 10.8,
    message = 'All tests passed'
WHERE id = :'run_id';


SELECT
    r.id,
    r.status,
    a.attempt_number,
    a.score,
    a.generation_time,
    a.evaluation_time
FROM runs r
JOIN attempts a ON r.id = a.run_id
WHERE r.id = :'run_id'
ORDER BY a.attempt_number;


SELECT
    a.attempt_number,
    COUNT(*) AS total_tests,
    COUNT(*) FILTER (
        WHERE t.verdict = 'accepted'
    ) AS passed_tests
FROM attempts a
JOIN test_results t
    ON a.run_id = t.run_id
    AND a.attempt_number = t.attempt_number
WHERE a.run_id = :'run_id'
GROUP BY a.attempt_number
ORDER BY a.attempt_number;


SELECT
    attempt_number,
    code,
    score
FROM attempts
WHERE run_id = :'run_id'
    AND score IS NOT NULL
ORDER BY score DESC, attempt_number ASC
LIMIT 1;


ROLLBACK;
