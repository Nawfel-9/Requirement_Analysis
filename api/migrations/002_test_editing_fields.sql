-- Migration: Add interactive test editing fields
-- Date: 2026-01-12

BEGIN;

-- Add new columns to test_cases table
ALTER TABLE test_cases 
ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
ADD COLUMN IF NOT EXISTS status TEXT DEFAULT 'pending' NOT NULL,
ADD COLUMN IF NOT EXISTS is_manual BOOLEAN DEFAULT FALSE NOT NULL,
ADD COLUMN IF NOT EXISTS is_edited BOOLEAN DEFAULT FALSE NOT NULL,
ADD COLUMN IF NOT EXISTS version INTEGER DEFAULT 1 NOT NULL;

-- Add check constraint for status
ALTER TABLE test_cases 
DROP CONSTRAINT IF EXISTS ck_testcase_status;

ALTER TABLE test_cases 
ADD CONSTRAINT ck_testcase_status CHECK (status IN ('pending', 'approved', 'rejected'));

-- Add index on status for efficient filtering
CREATE INDEX IF NOT EXISTS idx_test_cases_status ON test_cases(status);

-- Update existing test cases to have pending status
UPDATE test_cases SET status = 'pending' WHERE status IS NULL;

-- Add trigger to update updated_at timestamp
CREATE OR REPLACE FUNCTION update_test_cases_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS test_cases_updated_at_trigger ON test_cases;

CREATE TRIGGER test_cases_updated_at_trigger
    BEFORE UPDATE ON test_cases
    FOR EACH ROW
    EXECUTE FUNCTION update_test_cases_updated_at();

COMMIT;
