import io, struct
from server import PromptServer, BinaryEventTypes

# Same protocol as SwarmSaveAnimationWS: a 12346 'progress' marks that a video file follows, type 5 is mp4.
VIDEO_ID = 12346
MP4_TYPE = 5


class SwarmSaveVideoFileWS:
    """Sends an already-encoded video (eg from MiniMax H3 Extender's Final Decode) to SwarmUI as-is, without decoding it into memory."""

    @classmethod
    def INPUT_TYPES(s):
        return {"required": {"video": ("VIDEO",)}}

    CATEGORY = "SwarmUI/video"
    RETURN_TYPES = ()
    FUNCTION = "send"
    OUTPUT_NODE = True

    def send(self, video):
        source = video.get_stream_source()
        if isinstance(source, str):
            with open(source, "rb") as file:
                data = file.read()
        else:
            source.seek(0)
            data = source.read()
        out = io.BytesIO()
        out.write(struct.pack(">I", MP4_TYPE))
        out.write(data)
        server = PromptServer.instance
        server.send_sync("progress", {"value": VIDEO_ID, "max": VIDEO_ID}, sid=server.client_id)
        server.send_sync(BinaryEventTypes.PREVIEW_IMAGE, out.getvalue(), sid=server.client_id)
        return {}


NODE_CLASS_MAPPINGS = {
    "SwarmSaveVideoFileWS": SwarmSaveVideoFileWS,
}
