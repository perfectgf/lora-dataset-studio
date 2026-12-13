"""Ideogram 4.6 in the LDS Studio: the graphs of ComfyUI's two official templates."""
import pytest

from app.services import ideogram_studio as ideo
from app.services import lora_test_studio as studio
from app.utils.trained_image_workflows import (
    ASSET_SPECS, IDEOGRAM_CAPTION_NODE, REQUIRED_NODES, build_ideogram46_workflow,
    ideogram_dims, ideogram_grid_size)

ASSETS = {slot: spec['filename'] for slot, spec in ASSET_SPECS['ideogram46'].items()}


def build(mode='t2i', **overrides):
    images = overrides.pop('images', ('lds_src.png', 'lds_ref_a.png', 'lds_ref_b.png') if mode == 'edit' else ())
    kwargs = {'snapback_reference': overrides.pop('snapback_reference', 'lds_src_original.png'),
              'mask': overrides.pop('mask', None), 'caption': overrides.pop('caption', None),
              'source_size': overrides.pop('source_size', None)}
    value = {'mode': mode, **overrides}
    if mode == 'edit':
        value.setdefault('references', [{'id': c * 64} for c in 'abc'[:len(images)]])
    options = ideo.normalize_options(value)
    return build_ideogram46_workflow(assets=ASSETS, prompt='A poster that says "OPEN"', seed=42,
                                     width=1152, height=1728, options=options, images=images,
                                     filename_prefix='LDS_test', **kwargs)


def by_class(graph, class_type):
    return [key for key, node in graph.items() if node['class_type'] == class_type]


def assert_links_resolve(graph):
    for node in graph.values():
        for value in node['inputs'].values():
            if isinstance(value, list):
                assert value[0] in graph


def test_text_to_image_matches_the_official_template():
    graph = build()
    assert_links_resolve(graph)
    assert {node['class_type'] for node in graph.values()} <= set(REQUIRED_NODES['ideogram46'])
    clip = graph['clip']['inputs']
    assert (clip['clip_name'], clip['type']) == ('qwen3vl_8b_int8_convrot.safetensors', 'ideogram4')
    assert graph['unet']['inputs'] == {'unet_name': 'ideogram_4.6_int8_convrot.safetensors',
                                       'weight_dtype': 'default'}
    assert graph['vae']['inputs']['vae_name'] == 'flux2-vae.safetensors'
    # The LoRA only rewrites the prompt: text encoder only, and only for the magic prompt.
    lora = graph['magic_prompt_lora']['inputs']
    assert (lora['strength_model'], lora['strength_clip']) == (0.0, 1.0)
    assert (lora['model'], lora['clip']) == (['unet', 0], ['clip', 0])
    rewrite = graph['magic_prompt']['inputs']
    assert rewrite['clip'] == ['magic_prompt_lora', 1]
    assert (rewrite['seed'], rewrite['max_length'], rewrite['temperature'], rewrite['top_k'],
            rewrite['top_p']) == (42, 8192, 0.7, 20, 0.8)
    assert (rewrite['width'], rewrite['height']) == (1152, 1728)
    assert not [key for key in rewrite if key.startswith('images.')]
    assert graph[IDEOGRAM_CAPTION_NODE] == {'class_type': 'PreviewAny',
                                            'inputs': {'source': ['magic_prompt', 0]}}
    # The caption is encoded by the text encoder WITHOUT the LoRA.
    assert graph['encode']['inputs'] == {'text': [IDEOGRAM_CAPTION_NODE, 0], 'clip': ['clip', 0]}
    users_of_lora = [key for key, node in graph.items()
                     if ['magic_prompt_lora', 0] in node['inputs'].values()
                     or ['magic_prompt_lora', 1] in node['inputs'].values()]
    assert users_of_lora == ['magic_prompt']
    # No CFG, no negative: BasicGuider over the base model.
    assert graph['guider']['inputs'] == {'model': ['unet', 0], 'conditioning': ['encode', 0]}
    assert graph['sampler']['inputs'] == {'sampler_name': 'euler'}
    assert graph['sigmas']['inputs'] == {'steps': 12, 'width': 1152, 'height': 1728,
                                         'mu': 1.25, 'std': 2.25, 'alpha': 0.25}
    assert graph['latent']['class_type'] == 'EmptyFlux2LatentImage'
    assert graph['sample']['inputs'] == {'noise': ['noise', 0], 'guider': ['guider', 0],
                                         'sampler': ['sampler', 0], 'sigmas': ['sigmas', 0],
                                         'latent_image': ['latent', 0]}
    assert graph['decode']['inputs'] == {'samples': ['sample', 0], 'vae': ['vae', 0]}
    assert graph['save']['inputs']['images'] == ['decode', 0]
    assert not by_class(graph, 'Ideogram46Snapback') and not by_class(graph, 'ReferenceMultiLatent')


def test_magic_prompt_off_samples_the_text_as_typed_and_a_replay_samples_its_caption():
    graph = build(magic_prompt=False)
    assert not by_class(graph, 'LoraLoader') and not by_class(graph, 'Ideogram46MagicPrompt')
    assert graph['encode']['inputs'] == {'text': 'A poster that says "OPEN"', 'clip': ['clip', 0]}
    replay = build(caption='{"high_level_description":"a poster"}')
    assert not by_class(replay, 'Ideogram46MagicPrompt')
    assert replay['encode']['inputs']['text'] == '{"high_level_description":"a poster"}'


def test_image_edit_matches_the_official_template():
    graph = build('edit', mask='lds_mask.png', inpaint=False)
    assert_links_resolve(graph)
    assert {node['class_type'] for node in graph.values()} <= set(REQUIRED_NODES['ideogram46'])
    loads = ['image_1', 'image_2', 'image_3']
    assert [graph[key]['inputs']['image'] for key in loads] == ['lds_src.png', 'lds_ref_a.png', 'lds_ref_b.png']
    reference = graph['reference']['inputs']
    assert graph['reference']['class_type'] == 'ReferenceMultiLatent'
    # Without its VAE the references would be ignored in silence.
    assert reference['vae'] == ['vae', 0]
    assert reference['positive'] == ['encode', 0]
    assert reference['resolution'] == 'keep resolution'
    assert [reference[f'images.image{i}'] for i in range(3)] == [[key, 0] for key in loads]
    # The same pictures in the same order reach the magic prompt, the edited one first.
    rewrite = graph['magic_prompt']['inputs']
    assert [rewrite[f'images.image{i}'] for i in range(1, 4)] == [[key, 0] for key in loads]
    assert rewrite['clip'] == ['magic_prompt_lora', 1]
    assert graph['encode']['inputs']['clip'] == ['clip', 0]
    assert graph['guider']['inputs']['conditioning'] == ['reference', 0]
    assert graph['sample']['inputs']['latent_image'] == ['reference', 2]
    assert not by_class(graph, 'EmptyFlux2LatentImage')
    snap = graph['snapback']['inputs']
    assert snap['image'] == ['decode', 0]
    # The source alone, as it was before the grid, so the Snapback restores its size.
    assert graph['snapback_source']['inputs']['image'] == 'lds_src_original.png'
    assert snap['reference'] == ['snapback_source', 0]
    assert graph['snapback_mask']['inputs'] == {'image': 'lds_mask.png', 'channel': 'red'}
    assert snap['mask'] == ['snapback_mask', 0]
    assert (snap['change_threshold'], snap['blur'], snap['feather'], snap['shade_match']) == (15.0, 8.0, 60.0, True)
    assert graph['save']['inputs']['images'] == ['snapback', 0]


def test_snapback_off_and_resized_references():
    graph = build('edit', snapback=False)
    assert not by_class(graph, 'Ideogram46Snapback')
    assert graph['save']['inputs']['images'] == ['decode', 0]
    resized = build('edit', reference_resolution='resize', snapback_reference='lds_src.png')
    assert resized['snapback']['inputs']['reference'] == ['image_1', 0]
    assert 'snapback_source' not in resized


def test_sizes_stay_on_the_32_pixel_grid():
    # The official template's canvas: Resolution Selector, 2:3, 2 MP, multiple of 32.
    assert ideogram_dims('2:3', 'standard') == (1184, 1760)
    for aspect in ('1:1', '4:3', '3:4', '16:9', '9:16'):
        for tier in ('fast', 'standard', 'hq', 'max'):
            width, height = studio._aspect_dims(aspect, 'ideogram46', tier, 1.0)
            assert width % 32 == height % 32 == 0
    assert ideogram_grid_size(1000, 1500) == (992, 1472)
    # Every Studio format gets its own proportions, whatever list sent it.
    for aspect, (rw, rh) in {'5:4': (5, 4), '4:5': (4, 5), '3:2': (3, 2), '2:3': (2, 3),
                             '16:10': (16, 10), '10:16': (10, 16), '21:9': (21, 9),
                             '9:20': (9, 20), '2:1': (2, 1)}.items():
        width, height = ideogram_dims(aspect, 'standard')
        assert width % 32 == height % 32 == 0
        assert abs(width / height - rw / rh) < 0.05 and abs(width * height - 2 * 1024**2) < 0.08 * 2 * 1024**2
    assert ideogram_dims('not a ratio') == ideogram_dims('1:1')
    width, height = ideogram_grid_size(4000, 3000, 1.0)
    assert width % 32 == height % 32 == 0 and abs(width * height - 1024**2) < 0.1 * 1024**2


@pytest.mark.parametrize('value', [
    {'mode': 'paint'}, {'steps': 0}, {'alpha': 3}, {'sampler': 'not_a_sampler'},
    {'mode': 't2i', 'references': [{'id': 'a' * 64}]}, {'mode': 'edit'},
    {'mode': 'edit', 'references': [{'id': '../x'}]}, {'magic_prompt': 'yes'},
])
def test_invalid_options_are_refused(value):
    with pytest.raises(ValueError):
        ideo.normalize_options(value)


def test_studio_offers_ideogram_and_its_options(client):
    families = client.get('/api/studio/families').json['families']
    assert any(row['id'] == 'ideogram46' for row in families)
    response = client.get('/api/studio/ideogram/options')
    assert response.status_code == 200
    assert response.json['defaults']['steps'] == 12


def test_loras_load_on_the_diffusion_model_and_the_magic_prompt_adapter_stays_alone():
    loras = [{'filename': 'ideogram46/style.safetensors', 'strength': 0.8},
             {'filename': 'ideogram46/detail.safetensors', 'strength': 1.0}]
    options = ideo.normalize_options({'mode': 't2i'})
    graph = build_ideogram46_workflow(assets=ASSETS, prompt='fox', seed=1, width=1024, height=1024,
                                      options=options, loras=loras,
                                      allowed_loras={item['filename'] for item in loras})
    assert_links_resolve(graph)
    assert {node['class_type'] for node in graph.values()} <= set(REQUIRED_NODES['ideogram46'])
    assert graph['lora_0']['inputs'] == {'model': ['unet', 0], 'lora_name': 'ideogram46/style.safetensors',
                                         'strength_model': 0.8}
    assert graph['lora_1']['inputs']['model'] == ['lora_0', 0]
    assert graph['guider']['inputs']['model'] == ['lora_1', 0]
    # The magic prompt adapter only rewrites: text encoder branch, base model input.
    assert graph['magic_prompt_lora']['inputs']['model'] == ['unet', 0]
    assert graph['encode']['inputs']['clip'] == ['clip', 0]
    with pytest.raises(ValueError):
        build_ideogram46_workflow(assets=ASSETS, prompt='fox', seed=1, width=1024, height=1024,
                                  options=options, loras=loras, allowed_loras=set())


def test_the_caption_keeps_every_trigger_the_magic_prompt_dropped():
    import re
    from app.utils.trained_image_workflows import ensure_ideogram_triggers
    options = ideo.normalize_options({'mode': 't2i'})
    graph = build_ideogram46_workflow(assets=ASSETS, prompt='ohwx, mira, a fox', seed=1, width=1024,
                                      height=1024, options=options, triggers=['ohwx', 'mira'])
    assert_links_resolve(graph)
    assert graph['magic_prompt']['inputs']['prompt'] == 'ohwx, mira, a fox'
    guards = by_class(graph, 'RegexReplace')
    assert len(guards) == 2
    assert graph[IDEOGRAM_CAPTION_NODE]['inputs']['source'] == ['magic_prompt_trigger_1', 0]
    assert graph['magic_prompt_trigger_0']['inputs']['string'] == ['magic_prompt', 0]
    assert graph['encode']['inputs']['text'] == [IDEOGRAM_CAPTION_NODE, 0]

    def run(text):  # what the two nodes do, in graph order (RegexReplace: re.sub, IGNORECASE)
        for key in ('magic_prompt_trigger_0', 'magic_prompt_trigger_1'):
            node = graph[key]['inputs']
            text = re.sub(node['regex_pattern'], node['replace'], text, count=node['count'], flags=re.IGNORECASE)
        return text
    caption = '{"high_level_description":"A fox in snow","compositional_deconstruction":{"elements":[]}}'
    assert run(caption) == ('{"high_level_description":"ohwx, mira, A fox in snow",'
                            '"compositional_deconstruction":{"elements":[]}}')
    kept = '{"high_level_description":"Mira and her ohwx fox","compositional_deconstruction":{}}'
    assert run(kept) == kept
    edit = '{"instruction_caption":{"high_level_instruction":"Make the sky pink"}}'
    assert run(edit) == '{"instruction_caption":{"high_level_instruction":"ohwx, mira, Make the sky pink"}}'
    assert run('a plain caption') == 'ohwx, mira, a plain caption'
    assert ensure_ideogram_triggers(caption, ['ohwx', 'mira']) == run(caption)
    # A replayed caption gets the same guarantee; As typed keeps the injected prompt.
    replay = build_ideogram46_workflow(assets=ASSETS, prompt='x', seed=1, width=1024, height=1024,
                                       options=options, caption=caption, triggers=['ohwx'])
    assert replay['encode']['inputs']['text'].startswith('{"high_level_description":"ohwx, A fox')
    typed = build_ideogram46_workflow(assets=ASSETS, prompt='ohwx, a fox', seed=1, width=1024, height=1024,
                                      options=ideo.normalize_options({'magic_prompt': False}), triggers=['ohwx'])
    assert typed['encode']['inputs']['text'] == 'ohwx, a fox' and not by_class(typed, 'RegexReplace')


def test_a_cell_tests_its_checkpoint_with_the_stacked_loras_and_their_triggers(monkeypatch):
    from app.services import trained_image_models
    monkeypatch.setattr(trained_image_models, 'resolve_family_assets', lambda family, base=None: dict(ASSETS))
    monkeypatch.setattr(studio, '_resolve_lora_abs_path', lambda name: None)
    graph = studio._build_cell_workflow(
        '1', 'ideogram46/mira-000500.safetensors', 0.75, 'a portrait', 7, None,
        {'ideogram46/mira-000500.safetensors'}, width=1024, height=1024, train_type='ideogram46',
        extra_loras=[{'filename': 'ideogram46/style.safetensors', 'strength': 1.0}],
        trigger_word='mira', ideogram_options={'mode': 't2i'})
    assert graph['lora_0']['inputs'] == {'model': ['unet', 0], 'strength_model': 0.75,
                                         'lora_name': 'ideogram46/mira-000500.safetensors'}
    assert graph['lora_1']['inputs']['lora_name'] == 'ideogram46/style.safetensors'
    assert graph['guider']['inputs']['model'] == ['lora_1', 0]
    assert graph['magic_prompt']['inputs']['prompt'] == 'mira, a portrait'
    pattern = graph['magic_prompt_trigger_0']['inputs']['regex_pattern']
    assert 'mira' in pattern


def test_an_ideogram_lora_reads_as_ideogram_never_as_z_image(monkeypatch, tmp_path):
    from app.services import lora_training as lt
    from app.utils.comfyui import family_of_lora
    toolkit = {f'diffusion_model.layers.{i}.{part}.lora_{ab}.weight' for i in range(2) for ab in 'AB'
               for part in ('attention.qkv', 'attention.o', 'feed_forward.w1', 'adaln_modulation')}
    kohya = {'lora_unet_layers_0_attention_o.lora_down.weight', 'lora_unet_layers_0_adaln_modulation.alpha'}
    zimage = {'diffusion_model.layers.0.attention.to_out.0.lora_A.weight',
              'diffusion_model.layers.0.adaLN_modulation.0.lora_A.weight'}
    assert lt._lora_arch_from_keys(toolkit) == 'ideogram46'
    assert lt._lora_arch_from_keys(kohya) == 'ideogram46'
    assert lt._lora_arch_from_keys(zimage) == 'zimage'
    assert lt._family_from_base_model_version('ideogram4') == 'ideogram46'
    assert lt.lora_arch_conflicts('zimage', 'ideogram46') and not lt.lora_arch_conflicts('ideogram46', 'ideogram46')
    assert family_of_lora('ideogram46\\style.safetensors') == 'ideogram46'
    from app.services import comfy_model_paths
    monkeypatch.setattr(lt, '_loras_root', lambda: str(tmp_path))
    monkeypatch.setattr(comfy_model_paths, 'search_roots', lambda kind: [])
    assert lt._lora_family_dirs('ideogram46') == [str(tmp_path / 'ideogram46')]


def test_an_inpaint_regenerates_the_mask_from_the_noised_source_and_pastes_it_back():
    graph = build('edit', mask='lds_mask_1000x1500.png', snapback_reference='lds_src_original.png',
                  source_size=(1000, 1500), denoise=0.6)
    assert_links_resolve(graph)
    assert {node['class_type'] for node in graph.values()} <= set(REQUIRED_NODES['ideogram46'])
    # The source stays the model's reference, with its VAE.
    assert graph['reference']['inputs']['vae'] == ['vae', 0]
    assert graph['guider']['inputs']['conditioning'] == ['reference', 0]
    # Its own latents start the sampling and are held outside the mask.
    assert graph['inpaint_encode']['inputs'] == {'pixels': ['image_1', 0], 'vae': ['vae', 0]}
    assert graph['inpaint_mask']['inputs'] == {'image': 'lds_mask_1000x1500.png', 'channel': 'red'}
    assert graph['inpaint_latent']['inputs'] == {'samples': ['inpaint_encode', 0], 'mask': ['inpaint_mask', 0]}
    assert graph['sample']['inputs']['latent_image'] == ['inpaint_latent', 0]
    # Force = the low part of the 4.6 schedule.
    assert graph['inpaint_sigmas']['inputs'] == {'sigmas': ['sigmas', 0], 'denoise': 0.6}
    assert graph['sample']['inputs']['sigmas'] == ['inpaint_sigmas', 1]
    # Pasted at the source's size on the source, through the mask times its soft inner edge.
    assert graph['inpaint_source']['inputs']['image'] == 'lds_src_original.png'
    assert graph['inpaint_scale']['inputs'] | {} == {'image': ['decode', 0], 'upscale_method': 'lanczos',
                                                     'width': 1000, 'height': 1500, 'crop': 'disabled'}
    assert graph['inpaint_alpha']['inputs']['operation'] == 'multiply'
    assert graph['inpaint_alpha']['inputs']['source'] == ['inpaint_mask', 0]
    paste = graph['inpaint_paste']['inputs']
    assert (paste['destination'], paste['source'], paste['mask']) == (
        ['inpaint_source', 0], ['inpaint_scale', 0], ['inpaint_alpha', 0])
    assert graph['save']['inputs']['images'] == ['inpaint_paste', 0]
    assert not by_class(graph, 'Ideogram46Snapback')


def test_inpaint_defaults_force_floor_and_the_replays_of_earlier_edits():
    defaults = ideo.normalize_options({'mode': 'edit', 'references': [{'id': 'a' * 64}], 'mask': {'id': 'b' * 64}})
    assert (defaults['inpaint'], defaults['denoise']) == (True, 1.0) and ideo.inpaints(defaults)
    full = build('edit', mask='m.png', source_size=(1152, 1728))
    assert full['inpaint_sigmas']['inputs']['denoise'] == 1.0 and 'inpaint_scale' not in full
    # At least one step always runs: 12 steps at force 0.02 would round to none.
    assert build('edit', mask='m.png', denoise=0.02)['inpaint_sigmas']['inputs']['denoise'] == 1 / 12
    # Without a mask an edit is the whole render with its Snapback; Inpaint off keeps the Snapback mask.
    plain = build('edit')
    assert not by_class(plain, 'SetLatentNoiseMask') and by_class(plain, 'Ideogram46Snapback')
    off = build('edit', mask='m.png', inpaint=False)
    assert not by_class(off, 'SetLatentNoiseMask') and off['snapback']['inputs']['mask'] == ['snapback_mask', 0]
    # A copy stored before Inpaint existed replays its Snapback mask as it ran.
    stored = {key: value for key, value in defaults.items() if key not in ('inpaint', 'denoise')}
    assert ideo.normalize_options(stored)['inpaint'] is False
    assert ideo.comparison_identity(stored) == ['ideogram', 'edit', True, ['a' * 64], 'b' * 64]
    assert ideo.comparison_identity(defaults)[-2:] == ['inpaint', 1.0]
    with pytest.raises(ValueError):
        ideo.normalize_options({'denoise': 0})
