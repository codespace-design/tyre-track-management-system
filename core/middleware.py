from django.utils.deprecation import MiddlewareMixin

class NoCacheMiddleware(MiddlewareMixin):
    def process_response(self, request, response):
        try:
            content_type = response.get('Content-Type', '')
        except Exception:
            content_type = ''
        if request.method in ('GET', 'HEAD') and 'text/html' in content_type:
            # Prevent browsers from caching authenticated pages
            response['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
            response['Pragma'] = 'no-cache'
            response['Expires'] = '0'
        return response
