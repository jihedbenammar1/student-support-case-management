# AI Use Evidence — UniSupport Debugging

**AI tool:** OpenAI ChatGPT  
**Original conversation date:** 6 November 2026  
**Topic:** Investigating a Flask / Jinja missing-template error  
**Evidence format:** Text excerpt from an actual ChatGPT conversation (not a screenshot)

## Error supplied during the debugging exchange

The user provided an application traceback that included:

```text
File "app/templates/base.html", line 79, in top-level template code
    {% include "partials/flashes.html" %}

jinja2.exceptions.TemplateNotFound: partials/flashes.html
```

## ChatGPT response (authentic excerpt)

> Bro, I found the problem. **This is not a Flask installation problem anymore.** Your Flask server is running, but one of the HTML template files is missing.
>
> The error tells us exactly which file:
>
> `jinja2.exceptions.TemplateNotFound: partials/flashes.html`
>
> In `app/templates/base.html`, line 79, your application tries to load:
>
> `{% include "partials/flashes.html" %}`
>
> But Flask cannot find that file.

## How this evidence relates to the assessment

This excerpt shows AI being used to interpret a genuine Flask traceback, locate the failing Jinja include, and suggest the source of a runtime failure. It is evidence of AI-assisted debugging; it does **not**, by itself, prove that the code was fixed, that tests passed, or that the application is secure.

**Provenance note:** The error and response above are drawn from the actual UniSupport ChatGPT debugging exchange of 6 November 2026. No replacement conversation or historical screenshot has been fabricated.

## Reference

OpenAI. (2026). *ChatGPT* [Large language model]. https://chatgpt.com/
