'use client';

import { useState, FormEvent } from 'react';
import { X } from 'lucide-react';

type TestCase = {
  id: string;
  test_id: string;
  req_id: string;
  title: string;
  priority: 'must' | 'should' | 'may' | 'unspecified';
  steps: string[];
  expected: string;
  status: 'pending' | 'approved' | 'rejected';
  is_manual: boolean;
  is_edited: boolean;
  version: number;
};

type TestCaseEditorProps = {
  testCase: TestCase;
  onSave: (updates: {
    title?: string;
    steps?: string[];
    expected?: string;
    priority?: 'must' | 'should' | 'may' | 'unspecified';
  }) => Promise<void>;
  onClose: () => void;
};

export function TestCaseEditor({ testCase, onSave, onClose }: TestCaseEditorProps) {
  const [title, setTitle] = useState(testCase.title);
  const [steps, setSteps] = useState(testCase.steps);
  const [expected, setExpected] = useState(testCase.expected);
  const [priority, setPriority] = useState(testCase.priority);
  const [saving, setSaving] = useState(false);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      await onSave({ title, steps, expected, priority });
      onClose();
    } catch (error: any) {
      alert(`Failed to save: ${error.message}`);
    } finally {
      setSaving(false);
    }
  };

  const addStep = () => {
    setSteps([...steps, '']);
  };

  const updateStep = (index: number, value: string) => {
    const newSteps = [...steps];
    newSteps[index] = value;
    setSteps(newSteps);
  };

  const removeStep = (index: number) => {
    setSteps(steps.filter((_, i) => i !== index));
  };

  return (
    <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50 p-4">
      <div className="bg-gray-800 rounded-lg shadow-xl max-w-2xl w-full max-h-[90vh] overflow-y-auto border border-gray-700">
        {/* Header */}
        <div className="flex items-center justify-between p-4 border-b border-gray-700 sticky top-0 bg-gray-800">
          <h2 className="text-lg font-semibold text-white">Edit Test Case: {testCase.test_id}</h2>
          <button
            onClick={onClose}
            className="text-gray-400 hover:text-gray-200"
          >
            <X size={20} />
          </button>
        </div>

        {/* Form */}
        <form onSubmit={handleSubmit} className="p-4 space-y-4">
          {/* Title */}
          <div>
            <label className="block text-sm font-medium text-gray-300 mb-1">
              Title
            </label>
            <input
              type="text"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              className="w-full px-3 py-2 bg-gray-700 border border-gray-600 rounded-md text-white focus:outline-none focus:ring-2 focus:ring-primary-500"
              required
            />
          </div>

          {/* Priority */}
          <div>
            <label className="block text-sm font-medium text-gray-300 mb-1">
              Priority
            </label>
            <select
              value={priority}
              onChange={(e) => setPriority(e.target.value as any)}
              className="w-full px-3 py-2 bg-gray-700 border border-gray-600 rounded-md text-white focus:outline-none focus:ring-2 focus:ring-primary-500"
            >
              <option value="must">Must</option>
              <option value="should">Should</option>
              <option value="may">May</option>
              <option value="unspecified">Unspecified</option>
            </select>
          </div>

          {/* Steps */}
          <div>
            <label className="block text-sm font-medium text-gray-300 mb-1">
              Test Steps
            </label>
            <div className="space-y-2">
              {steps.map((step, index) => (
                <div key={index} className="flex gap-2">
                  <span className="flex-shrink-0 w-6 text-sm text-gray-400 pt-2">{index + 1}.</span>
                  <textarea
                    value={step}
                    onChange={(e) => updateStep(index, e.target.value)}
                    className="flex-1 px-3 py-2 bg-gray-700 border border-gray-600 rounded-md text-white focus:outline-none focus:ring-2 focus:ring-primary-500"
                    rows={2}
                    required
                  />
                  <button
                    type="button"
                    onClick={() => removeStep(index)}
                    className="flex-shrink-0 text-red-400 hover:text-red-300 px-2"
                  >
                    <X size={16} />
                  </button>
                </div>
              ))}
            </div>
            <button
              type="button"
              onClick={addStep}
              className="mt-2 text-sm text-primary-400 hover:text-primary-300"
            >
              + Add step
            </button>
          </div>

          {/* Expected */}
          <div>
            <label className="block text-sm font-medium text-gray-300 mb-1">
              Expected Outcome
            </label>
            <textarea
              value={expected}
              onChange={(e) => setExpected(e.target.value)}
              className="w-full px-3 py-2 bg-gray-700 border border-gray-600 rounded-md text-white focus:outline-none focus:ring-2 focus:ring-primary-500"
              rows={3}
              required
            />
          </div>

          {/* Actions */}
          <div className="flex gap-2 justify-end pt-4 border-t border-gray-700">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2 text-sm border border-gray-600 text-gray-300 rounded-md hover:bg-gray-700"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={saving}
              className="px-4 py-2 text-sm bg-primary-600 text-white rounded-md hover:bg-primary-700 disabled:opacity-50"
            >
              {saving ? 'Saving...' : 'Save Changes'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
