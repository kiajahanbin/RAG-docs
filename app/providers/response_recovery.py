"""One bounded recovery for empty responses, never for refused or invalid content."""


def empty_transient_response(result):
    choices = getattr(result, 'choices', None)
    if not isinstance(choices, (list, tuple)) or len(choices) != 1:
        return False
    choice = choices[0]
    message = getattr(choice, 'message', None)
    if message is None or getattr(message, 'refusal', None) or getattr(message, 'tool_calls', None) or getattr(message, 'function_call', None):
        return False
    reason = getattr(choice, 'finish_reason', None)
    content = getattr(message, 'content', None)
    return reason in (None, 'stop', 'error') and (content is None or isinstance(content, str) and not content.strip())


def recovery_details(result):
    """Keep accounting evidence without retaining model prose."""
    reason = getattr(result.choices[0], 'finish_reason', None)
    usage = getattr(result, 'usage', None)
    return {'finish_reason': reason if reason in (None, 'stop', 'error') else 'other',
            'usage': usage.model_dump() if usage is not None and hasattr(usage, 'model_dump') else {}}
