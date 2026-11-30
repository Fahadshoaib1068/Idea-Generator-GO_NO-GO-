-- Runs once when the Compose PostgreSQL volume is first created.
-- A separate database for integration tests, which create and drop tables freely.
CREATE DATABASE idea_validator_test OWNER app;
