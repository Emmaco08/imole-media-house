import io
import json

from PIL import Image, ImageChops

from app.utils import ad_story, ad_vision, og_image


def test_every_article_template_uses_the_photo(monkeypatch):
    for style in og_image.OG_STYLES:
        def render(colour):
            monkeypatch.setattr(og_image, '_fetch_photo', lambda _: Image.new('RGB', (680, 550), colour))
            data = og_image.render_article_og_card(title='Live on the Lagos waterfront', style=style)
            return Image.open(io.BytesIO(data))

        delta = ImageChops.difference(render('blue'), render('red'))
        assert delta.convert('L').histogram()[0] < 0.85 * 1200 * 630, style


def test_local_photo_and_missing_image(tmp_path):
    from flask import Flask
    app = Flask(__name__)
    app.config['UPLOAD_FOLDER'] = str(tmp_path)
    Image.new('RGB', (80, 125), 'red').save(tmp_path / 'photo.png')
    with app.test_request_context():
        assert og_image._fetch_photo('/uploads/photo.png?v=7').size == (80, 125)
        assert og_image._fetch_photo('/uploads/missing.png') is None
        assert og_image._fetch_photo('/uploads/../photo.png') is None


def test_smart_ads_contact_evidence_and_uncertain_numbers():
    words = ['Sample school', 'Limited slots available', 'Apply now!', 'www.sampleacademycom',
             '08098765432', '090478688', '07011112222']
    lines = [dict(text=value, box=[.1, i/8, .6, i/8+.04], confidence=93)
             for i, value in enumerate(words)]
    draft = ad_story.analyse(Image.new('RGB', (540, 800), 'white'), json.dumps(lines))
    assert draft['site'] == 'www.sampleacademy.com'
    assert 'www.sampleacademycom' in draft['uncertain']
    assert draft['action'] == 'Apply now'
    assert draft['phones'] == ['08098765432', '07011112222']
    assert '090478688' in draft['uncertain']
    result = ad_vision._merge_ai_result(
        dict(site='sampleacademy.org', phones=['08098765432','07012121212'],
             all_text=['sampleacademy.org','07012121212']),
        draft, lines, is_vision=True)
    assert result['site'] == draft['site']
    assert result['phones'] == draft['phones']
    assert result['uncertain']


def test_smart_ads_motion_changes_artwork_while_contacts_stay_still():
    offer = dict(palette=['#101a30','#ffcc60','#eeeedd'], brand='School', action='Book now',
                 site='example.com', phones=['08098765432'], hero=[0,0,1,1],
                 pages=[dict(title='Summer school', items=['Music on the waterfront'])],
                 timing='7', design='editorial_split')
    data = ad_story.render_story(Image.new('RGB', (600, 400), 'navy'), json.dumps(offer))
    with Image.open(io.BytesIO(data)) as gif:
        first = gif.convert('RGB')
        assert gif.info['duration'] == 7000
        gif.seek(gif.n_frames//2)
        delta = ImageChops.difference(first, gif.convert('RGB'))
        assert delta.crop((0,0,1080,290)).getbbox()
        assert not delta.crop((0,300,1080,360)).getbbox()
