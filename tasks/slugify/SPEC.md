# slugify(title, max_length=50) -> str

Turn an article title into a URL slug.

- Lowercase ASCII letters, digits and single hyphens only: `"Hello, World!"` becomes `"hello-world"`.
- Accented letters lose their accents: `"Café Crème"` becomes `"cafe-creme"`.
- No leading, trailing or repeated hyphens.
- At most `max_length` characters, cut at a word boundary (never in the middle of a word),
  unless the first word alone is longer, in which case cut that word.
- A title with no usable characters returns `"untitled"`.
