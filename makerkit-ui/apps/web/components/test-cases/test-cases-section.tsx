'use client';

import { useState, useEffect } from 'react';
import { TestCaseCard } from './test-case-card';
import { TestCaseEditor } from './test-case-editor';
import { ManualTestForm } from './manual-test-form';
import { Plus, Filter, Download, FileText } from 'lucide-react';
import { useSupabase } from '@kit/supabase/hooks/use-supabase';
import { createApiClient } from '~/lib/api-client';
import { Button } from '../ui/button';
import { Badge } from '../ui/badge';

type TestCase = {
  id: string;
  test_id: string;
  req_id: string;
  title: string;
  steps: string[];
  expected: string;
  priority: 'must' | 'should' | 'may' | 'unspecified';
  status: 'pending' | 'approved' | 'rejected';
  is_manual: boolean;
  is_edited: boolean;
  version: number;
};

type TestCasesSectionProps = {
  conversationId: string;
};

export function TestCasesSection({ conversationId }: TestCasesSectionProps) {
  const supabase = useSupabase();
  const api = createApiClient(supabase);

  const [testCases, setTestCases] = useState<TestCase[]>([]);
  const [requirementIds, setRequirementIds] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const [filter, setFilter] = useState<'all' | 'pending' | 'approved' | 'rejected'>('all');
  const [editingTest, setEditingTest] = useState<TestCase | null>(null);
  const [showManualForm, setShowManualForm] = useState(false);
  const [regenerating, setRegenerating] = useState<string | null>(null);

  useEffect(() => {
    loadTestCases();
    loadRequirements();
  }, [conversationId]);

  const loadTestCases = async () => {
    setLoading(true);
    try {
      const status = filter === 'all' ? undefined : filter;
      const data = await api.listTestCases(conversationId, status);
      setTestCases(data);
    } catch (error: any) {
      console.error('Failed to load test cases:', error);
      alert(`Error loading tests: ${error.message}`);
    } finally {
      setLoading(false);
    }
  };

  const loadRequirements = async () => {
    try {
      // Fetch requirements from backend API to populate manual test dropdown
      const data = await api.listRequirements(conversationId);
      setRequirementIds(data.map((req: any) => req.req_id));
    } catch (error) {
      console.error('Failed to load requirements:', error);
      // Set empty array on error so UI doesn't break
      setRequirementIds([]);
    }
  };

  useEffect(() => {
    loadTestCases();
  }, [filter]);

  const handleEdit = (test: TestCase) => {
    setEditingTest(test);
  };

  const handleSaveEdit = async (testId: string, updates: any) => {
    try {
      await api.updateTestCase(conversationId, testId, updates);
      await loadTestCases();
      setEditingTest(null);
    } catch (error: any) {
      throw error; // Let the editor handle the error display
    }
  };

  const handleRegenerate = async (testId: string) => {
    if (!confirm('Regenerate this test case using LLM? This will create a new version.')) {
      return;
    }
    setRegenerating(testId);
    try {
      await api.regenerateTestCase(conversationId, testId);
      await loadTestCases();
    } catch (error: any) {
      alert(`Failed to regenerate: ${error.message}`);
    } finally {
      setRegenerating(null);
    }
  };

  const handleApprove = async (testId: string) => {
    try {
      await api.approveTestCase(conversationId, testId);
      await loadTestCases();
    } catch (error: any) {
      alert(`Failed to approve: ${error.message}`);
    }
  };

  const handleReject = async (testId: string) => {
    try {
      await api.rejectTestCase(conversationId, testId);
      await loadTestCases();
    } catch (error: any) {
      alert(`Failed to reject: ${error.message}`);
    }
  };

  const handleDelete = async (testId: string) => {
    if (!confirm('Delete this test case? This cannot be undone.')) {
      return;
    }
    try {
      await api.deleteTestCase(conversationId, testId);
      await loadTestCases();
    } catch (error: any) {
      alert(`Failed to delete: ${error.message}`);
    }
  };

  const handleCreateManual = async (testData: any) => {
    try {
      await api.createManualTestCase(conversationId, testData);
      await loadTestCases();
      setShowManualForm(false);
    } catch (error: any) {
      throw error; // Let the form handle the error display
    }
  };

  const handleExport = () => {
    // Use the existing CSV export endpoint (backward compatibility)
    window.open(`/api/generate-tests/export/tests.csv?conversation_id=${conversationId}`, '_blank');
  };

  const filteredTests = testCases;

  return (
    <div className="flex flex-col h-full">
      {/* Header with actions */}
      <div className="flex items-center justify-between p-6 border-b border-gray-700 bg-gray-800">
        <div className="flex items-center gap-4">
          <h2 className="text-2xl font-bold text-white">Test Cases</h2>
          <Badge variant="default" size="md">
            {testCases.length} test{testCases.length !== 1 ? 's' : ''}
          </Badge>
        </div>

        <div className="flex items-center gap-3">
          {/* Filter buttons */}
          <div className="flex items-center gap-1 bg-gray-700 border border-gray-600 rounded-lg overflow-hidden shadow-sm">
            {(['all', 'pending', 'approved', 'rejected'] as const).map(f => (
              <button
                key={f}
                onClick={() => setFilter(f)}
                className={`px-4 py-2 text-sm font-medium capitalize transition-all ${filter === f
                  ? 'bg-primary-600 text-white shadow-sm'
                  : 'bg-gray-700 text-gray-300 hover:bg-gray-600'
                  }`}
              >
                {f}
              </button>
            ))}
          </div>

          {/* Action buttons */}
          <Button
            variant="primary"
            size="md"
            onClick={() => setShowManualForm(true)}
            disabled={requirementIds.length === 0}
            icon={<Plus size={18} />}
          >
            Add Test
          </Button>

          <Button
            variant="outline"
            size="md"
            onClick={handleExport}
            disabled={testCases.length === 0}
            icon={<Download size={18} />}
          >
            Export
          </Button>
        </div>
      </div>

      {/* Test cases list */}
      <div className="flex-1 overflow-y-auto p-6 bg-gray-900">
        {loading ? (
          <div className="flex flex-col items-center justify-center py-16">
            <div className="spinner h-12 w-12 mb-4"></div>
            <p className="text-gray-400 font-medium">Loading test cases...</p>
          </div>
        ) : filteredTests.length === 0 ? (
          <div className="flex flex-col items-center justify-center py-16 text-center">
            <div className="bg-primary-900/30 rounded-full p-6 mb-4">
              <FileText className="h-12 w-12 text-primary-400" />
            </div>
            {filter === 'all' ? (
              <div>
                <h3 className="text-lg font-semibold text-white mb-2">No test cases yet</h3>
                <p className="text-gray-400 mb-6 max-w-md">
                  Generate tests automatically from requirements or create manual tests to get started.
                </p>
                <Button
                  variant="primary"
                  size="md"
                  onClick={() => setShowManualForm(true)}
                  disabled={requirementIds.length === 0}
                  icon={<Plus size={18} />}
                >
                  Create Your First Test
                </Button>
              </div>
            ) : (
              <div>
                <h3 className="text-lg font-semibold text-white mb-2">No {filter} tests</h3>
                <p className="text-gray-400">Try selecting a different filter to view other test cases.</p>
              </div>
            )}
          </div>
        ) : (
          <div className="space-y-4">
            {filteredTests.map(test => (
              <TestCaseCard
                key={test.id}
                testCase={test}
                onEdit={() => handleEdit(test)}
                onRegenerate={() => handleRegenerate(test.id)}
                onApprove={() => handleApprove(test.id)}
                onReject={() => handleReject(test.id)}
                onDelete={() => handleDelete(test.id)}
                isRegenerating={regenerating === test.id}
              />
            ))}
          </div>
        )}
      </div>

      {/* Modals */}
      {editingTest && (
        <TestCaseEditor
          testCase={editingTest}
          onSave={(updates) => handleSaveEdit(editingTest.id, updates)}
          onClose={() => setEditingTest(null)}
        />
      )}

      {showManualForm && (
        <ManualTestForm
          requirementIds={requirementIds}
          onSave={handleCreateManual}
          onClose={() => setShowManualForm(false)}
        />
      )}
    </div>
  );
}
