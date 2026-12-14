import assert from 'node:assert/strict';
import test from 'node:test';
import { mountHook } from '../../tests/support/hookRuntime.mjs';

const { useStudioForm } = await import('./useStudioForm.js');

test('a single Ideogram LoRA uses a fresh fill description without overwriting its saved prompt', () => {
  const form = mountHook(useStudioForm, { prompt: 'portrait' }, 7, 'ideogram46');
  const edit = (operation, steps = 12) => form.read().setIdeogramOptions({ mode: 'edit', operation, steps });
  try {
    assert.equal(form.read().effectivePrompt, 'portrait');
    form.read().setPromptText('change the coat');
    edit('extend');
    assert.equal(form.read().effectivePrompt, '');
    form.read().setPromptText('a quiet street');
    edit('extend', 15);
    assert.equal(form.read().effectivePrompt, 'a quiet street');
    assert.equal(form.read().promptText, 'change the coat');
    const lateDescription = form.read().setPromptText;
    edit('reframe');
    lateDescription('an old description');
    assert.equal(form.read().effectivePrompt, '');
    form.read().setPromptText('more sky');
    edit('edit');
    assert.equal(form.read().effectivePrompt, 'change the coat');
    edit('extend');
    assert.equal(form.read().effectivePrompt, '');
    form.read().setIdeogramOptions({ mode: 't2i' });
    assert.equal(form.read().effectivePrompt, 'change the coat');
  } finally {
    form.unmount();
  }
});
