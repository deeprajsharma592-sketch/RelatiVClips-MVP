"""Public generation errors and short-lived per-owner verification holds."""
from ..utils.youtube_urls import search_youtube_id as youtube_id

CHALLENGE = 'YouTube requested verification for this video. Use Upload with the original file or try again in 15 minutes.'
OLD_CHALLENGE = 'YouTube requires sign-in for this link. Use Upload to clip the original video file.'
SAFE = {
    'Caption translation unavailable. Please retry.',
    'Clip rendering timed out. Try fewer clips.',
    "Couldn't download YouTube audio. Please retry or upload the video.",
    "Couldn't download the YouTube video segment. Please retry or upload the video.",
    'GPU rendering is temporarily unavailable. Your credits were not used. Please retry in a few minutes.',
    'Media storage unavailable. Please retry later.',
    'No compatible video format was available. Use Upload with the original file.',
    'No complete clips in the selected time range. Try a wider section.',
    'No playable clips available.',
    'No playable clips were rendered. Try a different source.',
    'No standalone clip passed the checks. Try a longer section with clear speech.',
    'No usable moments in this range. Choose a longer section.',
    'No usable speech or clip moments found. Try a different video.',
    'Processing failed. Please retry later.',
    'Processing timed out. Please retry later.',
    'Select timestamps within the source video.',
    'Story selection failed. Please retry later.',
    'This video exceeds the duration limit for your plan.',
    'This video is unavailable or was removed. Try a different link.',
    'Transcription unavailable. Please retry later.',
    'Video duration unavailable. Enter exact start and end timestamps.',
    'Video rendering failed. Please retry or upload the source.',
    'Worker unavailable. Reserved credits were released. Please retry.',
    'Faceless 2D video rendering failed. Your credits were refunded. Please retry.',
    'Narration synthesis failed. Your credits were refunded. Please retry.',
    'YouTube refused the media download. Try again later or use Upload with the original file.',
    CHALLENGE,
    "Copyright check unavailable. Please retry later.",
}


def recently_blocked(video, rows):
    return any(youtube_id(url) == video for url in rows) if video else False


def _is_safe_error(error: object) -> bool:
    if not isinstance(error, str):
        return False
    return error in SAFE or error.startswith("Generation cancelled.")


def public_status(status):
    result = dict(status)
    error = result.get("error")
    if error == OLD_CHALLENGE:
        result["error"] = CHALLENGE
    elif error is not None and not _is_safe_error(error):
        result["error"] = "Processing failed. Please retry later."
    if result.get("status") == "failed":
        result.update(current_step="Failed", step_name="Failed")
    return result
