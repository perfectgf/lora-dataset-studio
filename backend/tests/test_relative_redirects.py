"""LDS's own redirects stay relative, so a reverse proxy that rewrites Host
cannot send the browser to an address only the server can reach (the LDS Cloud
portal forwards with Host: localhost:15050)."""


def test_a_slash_redirect_behind_a_host_rewriting_proxy_stays_relative(client):
    response = client.get('/api/plugins?x=1', headers={'Host': 'localhost:15050'})
    assert response.status_code in (301, 308)
    assert response.headers['Location'] == '/api/plugins/?x=1'


def test_a_redirect_to_another_host_is_left_alone(app):
    from flask import redirect

    app.add_url_rule('/__test_external_redirect', 'test_external_redirect',
                     lambda: redirect('https://example.org/path'))
    response = app.test_client().get('/__test_external_redirect', headers={'Host': 'localhost:15050'})
    assert response.headers['Location'] == 'https://example.org/path'
