'use client';

import { useState, FormEvent } from 'react';
import { X, Plus } from 'lucide-react';

type ManualTestFormProps = {
  requirementIds: string[]; // Available req_ids to link to
  onSave: (testData: {
    req_id: string;
    title: string;
    steps: string[];
    expected: string;
    priority: 'must' | 'should' | 'may' | 'unspecified';
  }) => Promise<void>;
  onClose: () => void;
};

export function ManualTestForm({ requirementIds, onSave, onClose }: ManualTestFormProps) {
  const [reqId, setReqId] = useState(requirementIds[0] || '');
  const [title, setTitle] = useState('');
  const [steps, setSteps] = useState(['']);
  const [expected, setExpected] = useState('');
  const [priority, setPriority] = useState<'must' | 'should' | 'may' | 'unspecified'>('unspecified');
  const [saving, setSaving] = useState(false);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      await onSave({
        req_id: reqId,
        title,
        steps: steps.filter(s => s.trim()),
        expected,
        priority,
      });
      onClose();
    } catch (error: any) {
      alert(`Failed to create test: ${error.message}`);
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
    if (steps.length > 1) {
      setSteps(steps.filter((_, i) => i !== index));
    }
  };

  return (
    <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50 p-4">
      <div className="bg-gray-800 rounded-lg shadow-xl max-w-2xl w-full max-h-[90vh] overflow-y-auto border border-gray-700">
        {/* Header */}
        <div className="flex items-center justify-between p-4 border-b border-gray-700 sticky top-0 bg-gray-800">
          <h2 className="text-lg font-semibold text-white">Create Manual Test Case</h2>
          <button
            onClick={onClose}
            className="text-gray-400 hover:text-gray-200"
          >
            <X size={20} />
          </button>
        </div>

        {/* Form */}
        <form onSubmit={handleSubmit} className="p-4 space-y-4">
          {/* Requirement Link */}
          <div>
            <label className="block text-sm font-medium text-gray-300 mb-1">
              Link to Requirement *
            </label>
            <select
              value={reqId}
              onChange={(e) => setReqId(e.target.value)}
              className="w-full px-3 py-2 bg-gray-700 border border-gray-600 rounded-md text-white focus:outline-none focus:ring-2 focus:ring-primary-500"
              required
            >
              {requirementIds.length === 0 ? (
                <option value="">No requirements available</option>
              ) : (
                requirementIds.map(id => (
                  <option key={id} value={id}>{id}</option>
                ))
              )}
            </select>
          </div>

          {/* Title */}
          <div>
            <label className="block text-sm font-medium text-gray-300 mb-1">
              Test Title *
            </label>
            <input
              type="text"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="Brief description of what this test validates"
              className="w-full px-3 py-2 bg-gray-700 border border-gray-600 rounded-md text-white placeholder-gray-400 focus:outline-none focus:ring-2 focus:ring-primary-500"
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
              Test Steps *
            </label>
            <div className="space-y-2">
              {steps.map((step, index) => (
                <div key={index} className="flex gap-2">
                  <span className="flex-shrink-0 w-6 text-sm text-gray-400 pt-2">{index + 1}.</span>
                  <textarea
                    value={step}
                    onChange={(e) => updateStep(index, e.target.value)}
                    placeholder={`Step ${index + 1}`}
                    className="flex-1 px-3 py-2 bg-gray-700 border border-gray-600 rounded-md text-white placeholder-gray-400 focus:outline-none focus:ring-2 focus:ring-primary-500"
                    rows={2}
                    required
                  />
                  {steps.length > 1 && (
                    <button
                      type="button"
                      onClick={() => removeStep(index)}
                      className="flex-shrink-0 text-red-400 hover:text-red-300 px-2"
                    >
                      <X size={16} />
                    </button>
                  )}
                </div>
              ))}
            </div>
            <button
              type="button"
              onClick={addStep}
              className="mt-2 flex items-center gap-1 text-sm text-primary-400 hover:text-primary-300"
            >
              <Plus size={14} />
              Add step
            </button>
          </div>

          {/* Expected */}
          <div>
            <label className="block text-sm font-medium text-gray-300 mb-1">
              Expected Outcome *
            </label>
            <textarea
              value={expected}
              onChange={(e) => setExpected(e.target.value)}
              placeholder="What should happen when the test passes?"
              className="w-full px-3 py-2 bg-gray-700 border border-gray-600 rounded-md text-white placeholder-gray-400 focus:outline-none focus:ring-2 focus:ring-primary-500"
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
              disabled={saving || requirementIds.length === 0}
              className="px-4 py-2 text-sm bg-primary-600 text-white rounded-md hover:bg-primary-700 disabled:opacity-50 flex items-center gap-2"
            >
              {saving ? 'Creating...' : (
                <>
                  <Plus size={14} />
                  Create Test
                </>
              )}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
