/* One section of the help registry, moved verbatim (2026-08-24 split).
   ORDER MATTERS inside and across sections: helpRegistry.js concatenates
   the six section arrays in a fixed order, and for a given (chapter,
   anchor) the FIRST topic owns the "Open this screen →" button. */
export const WORKSPACE_SECTION_TOPICS = [
  // ---- Workspace: section-level topics (kind 'section') -------------------
  // workspace-images first so it owns the "Open this screen →" button for the
  // character-walkthrough anchor it shares with add / curation / export.
  { id: 'workspace-images', kind: 'section', title: 'Images',
    keywords: ['images', 'review', 'keep', 'reject', 'caption', 'tiles', 'overview'],
    guide: { chapter: 'using-the-app', anchor: 'the-character-walkthrough-reference-photo-trained-lora' },
    app: { route: '/datasets?section=images' } },
  { id: 'workspace-add', kind: 'section', title: 'Add images',
    keywords: ['add images', 'generate', 'reference', 'variations', 'import', 'photos'],
    guide: { chapter: 'using-the-app', anchor: 'the-character-walkthrough-reference-photo-trained-lora' },
    app: { route: '/datasets?section=add' } },
  { id: 'import-similar-photos', kind: 'action', title: 'Keep similar photos on import',
    keywords: ['import real photos', 'skip duplicates', 'near-duplicates', 'deduplication', 'similar images', 'exact copies'],
    guide: { chapter: 'using-the-app', anchor: 'keep-similar-photos-on-import' },
    app: { route: '/datasets?section=add&panel=import' } },
  { id: 'reference-edit-retry', kind: 'action', title: 'Retry a reference edit',
    keywords: ['reference edit', 'edit reference', 'retry edit', 'try again', 'same prompt',
      'same engine', 'used api', 'used engine', 'which api', 'candidate', 'discard', 'keep'],
    guide: { chapter: 'using-the-app', anchor: 'retry-a-reference-edit' },
    app: { route: '/datasets?section=add' } },
  { id: 'shot-catalog-json', kind: 'section', title: 'Shot catalog (JSON import)',
    keywords: ['shot catalog', 'json', 'import shots', 'export shots', 'custom shots',
      'chatgpt', 'llm', 'own shots', 'catalog file', 'imported', 'template'],
    guide: { chapter: 'using-the-app', anchor: 'your-own-shot-catalog-json-import' },
    app: { route: '/datasets?section=add' } },

  { id: 'workspace-curation', kind: 'section', title: 'Curation',
    keywords: ['curation', 'quality', 'face', 'watermark', 'clean', 'cleanup', 'rescue'],
    guide: { chapter: 'using-the-app', anchor: 'the-character-walkthrough-reference-photo-trained-lora' },
    app: { route: '/datasets?section=curation' } },
  { id: 'workspace-captions', kind: 'section', title: 'Captions',
    keywords: ['captions', 'caption', 'generate', 'leak', 'edit', 'bulk', 'text',
      'caption lab', 'compare', 'a/b', 'model', 'joycaption', 'ollama', 'vocabulary',
      'explicit', 'candidate', 'preview',
      'caption length', 'length', 'concise', 'detailed', 'short captions',
      'long captions', 'shorter', 'longer', 'verbose', 'too long', 'too short',
      'word count', 'one sentence', 'extra instructions',
      'appearance', 'omit', 'describe', 'hairstyle', 'hair', 'makeup', 'mascara',
      'facial hair', 'beard', 'glasses', 'identity leak', 'bind to trigger'],
    guide: { chapter: 'dataset-guide', anchor: '3-captions-the-make-or-break-step' },
    app: { route: '/datasets?section=captions' } },
  { id: 'workspace-export', kind: 'section', title: 'Import & export',
    keywords: ['export', 'import', 'training zip', 'backup', 'hugging face', 'merge', 'data',
      'import to bank', 'bank', 're-triage'],
    guide: { chapter: 'using-the-app', anchor: 'the-character-walkthrough-reference-photo-trained-lora' },
    app: { route: '/datasets?section=export' } },
  { id: 'workspace-training', kind: 'section', title: 'Training',
    keywords: ['training', 'train', 'lora', 'launch', 'cloud', 'local', 'preflight',
      'failed', 'exited 1', 'crash', 'error', 'pytorch', 'blackwell', 'rtx 50', 'sm_120',
      'no kernel image', 'cu128', 'readiness', 'not ready', 'ready to launch in the cloud',
      'full model', 'cloud-only'],
    guide: { chapter: 'dataset-guide', anchor: '5-pre-flight-checklist' },
    app: { route: '/datasets?section=training' } },
  { id: 'workspace-checkpoints', kind: 'section', title: 'Checkpoints & LoRAs',
    keywords: ['checkpoints', 'lora', 'epoch', 'checkpoint', 'results', 'import', 'comfyui',
      'graph', 'lineage', 'runs graph', 'continue', 'download'],
    guide: { chapter: 'dataset-guide', anchor: '6-after-training-pick-the-right-checkpoint' },
    app: { route: '/datasets?section=checkpoints' } },
  // A full model is not an adapter, and the panel gives it its own block and its
  // own verbs (quantize / send the fp8 twin / trash). It therefore needs its own
  // topic: searching "26 GB", "master" or "send to ComfyUI" must not land on the
  // LoRA deploy instructions, which say the opposite of what a full model needs.

  // Its own topic, not a line under "Full models": a merge is how most published
  // checkpoints are actually made, and someone searching "turbo", "bake",
  // "finetune" or "publish a checkpoint" is asking for THIS, not for the
  // quantize button or the LoRA deploy instructions.

  { id: 'workspace-studio', kind: 'section', title: 'Studio',
    keywords: ['studio', 'test', 'lora', 'checkpoint', 'winning settings'],
    guide: { chapter: 'dataset-guide', anchor: '6-after-training-pick-the-right-checkpoint' },
    app: { route: '/datasets?section=studio' } },
];
