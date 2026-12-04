"""Allowlisted email typography; never interpolate user-provided CSS."""

EMAIL_FONTS = {
    'arial': ('Arial', 'Arial,sans-serif', ''),
    'georgia': ('Georgia', 'Georgia,serif', ''),
    'manrope': ('Manrope', 'Manrope,Arial,sans-serif',
        'https://fonts.googleapis.com/css2?family=Manrope:wght@400;700&display=swap'),
    'playfair': ('Playfair Display', "'Playfair Display',Georgia,serif",
        'https://fonts.googleapis.com/css2?family=Playfair+Display:wght@400;700&display=swap'),
}
EMAIL_FONT_CHOICES = [(key, value[0]) for key, value in EMAIL_FONTS.items()]
