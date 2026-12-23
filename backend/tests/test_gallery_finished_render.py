"""GalleryImages.add_finished_render lists a picture a plugin made on its own: no source in the
Gallery, no Studio run, no LoRA."""
import os
import time

import pytest
from PIL import Image
from PIL.PngImagePlugin import PngInfo

FACTS = {'collection': 'panorama_360', 'title': '360° Panorama', 'prompt': 'a quiet lake', 'seed': 7,
         'model': 'Iris-360', 'aspect': '2:1'}


def _png(tmp_path):
    notes = PngInfo()
    notes.add_itxt('XML:com.adobe.xmp', '<x:xmpmeta>a full sphere</x:xmpmeta>')
    path = tmp_path / 'panorama.png'
    Image.new('RGB', (64, 32), (10, 120, 240)).save(path, pnginfo=notes)
    return path


def _feed(client, **query):
    return client.get('/api/gallery/images', query_string=query).get_json()


def test_the_picture_is_a_render_of_the_gallery_and_never_a_cell_of_the_studio(app, client, tmp_path):
    from app.services import lora_test_studio as studio
    from lds_sdk.images import GalleryImages
    picture, made = _png(tmp_path), time.time() - 86400
    with app.app_context():
        shown = GalleryImages('local').add_finished_render(picture, key='one', created=made, **FACTS)
        assert studio._cells().count() == 0, 'its marks must never count for a LoRA'
        assert GalleryImages('local').get(shown.id).status == 'done'
    (listed,) = _feed(client, kind='renders')['images']
    assert _feed(client, kind='improved')['images'] == []
    assert listed['id'] == shown.id and (listed['prompt'], listed['seed'], listed['aspect']) == ('a quiet lake', 7, '2:1')
    assert (listed['checkpoint'], listed['strength'], listed['base_model']) == (None, None, 'Iris-360')
    assert listed['created_at'][:16] == time.strftime('%Y-%m-%dT%H:%M', time.gmtime(made))
    assert _feed(client)['datasets'] == [{'id': shown.dataset_id, 'name': '360° Panorama', 'count': 1}]
    assert client.get(listed['url']).data == picture.read_bytes(), 'the file keeps its metadata'


def test_one_key_is_one_picture_and_a_renamed_dataset_is_still_the_one(app, client, tmp_path):
    from app.extensions import db
    from app.models import FaceDataset
    from app.services import face_dataset_service as fds
    from lds_sdk.images import GalleryImages
    picture = _png(tmp_path)
    with app.app_context():
        first = GalleryImages('local').add_finished_render(picture, key='one', **FACTS)
        db.session.get(FaceDataset, first.dataset_id).name = 'My places'
        db.session.commit()
        assert GalleryImages('local').add_finished_render(picture, key='one', **FACTS) == first
        second = GalleryImages('local').add_finished_render(picture, key='two', **FACTS)
        assert second.dataset_id == first.dataset_id and FaceDataset.query.count() == 1
        assert sorted(os.listdir(fds._dataset_dir(first.dataset_id))) == ['panorama_360_one.png', 'panorama_360_two.png']
        assert GalleryImages('someone-else').get(first.id) is None
    assert client.post('/api/gallery/images/delete', json={'image_ids': [first.id]}).status_code == 200
    assert [image['id'] for image in _feed(client)['images']] == [second.id]


@pytest.mark.parametrize('wrong', [{'collection': '../up'}, {'key': 'a/b'}, {'title': '  '}, {'picture_path': 'text'}])
def test_a_refused_picture_leaves_nothing_behind(app, client, tmp_path, wrong):
    from app.models import FaceDataset
    from lds_sdk.images import GalleryImages
    asked = {'picture_path': _png(tmp_path), 'key': 'one', **FACTS, **wrong}
    if wrong.get('picture_path'):
        asked['picture_path'] = tmp_path / 'notes.png'
        asked['picture_path'].write_text('not a picture')
    with app.app_context():
        with pytest.raises(ValueError):
            GalleryImages('local').add_finished_render(asked.pop('picture_path'), **asked)
        assert FaceDataset.query.count() == 0
