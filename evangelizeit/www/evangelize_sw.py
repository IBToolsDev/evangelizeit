# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""/evangelize-sw.js: the app's service worker, at the site root so that its scope can be /evangelize.

The frontend build writes www/evangelize-sw.js with the files of that build. Frappe's page cache would
keep the worker of an older build, so this page is never cached.
"""

no_cache = 1
