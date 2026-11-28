class NoStoreApiResponses:
    """Prevent browsers, proxies, and service-worker clients from caching API data."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.path == '/api' or request.path.startswith('/api/'):
            response['Cache-Control'] = 'no-store, private'
            response['Pragma'] = 'no-cache'
        return response
