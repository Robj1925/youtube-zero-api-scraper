import os
import re
import json
import random
import httpx
from fastapi import FastAPI, HTTPException, Path
from pydantic import BaseModel
from typing import List, Optional
from dotenv import load_dotenv

# Load configurations
load_dotenv()

app = FastAPI(
    title="YouTube Zero-API Scraper Service",
    description="Microservice to scrape public YouTube channel and video data on-demand without API keys or quota limits.",
    version="1.0.0"
)

# User-Agent list for rotation to prevent detection
USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:109.0) Gecko/20100101 Firefox/121.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.2 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
]

def get_client() -> httpx.Client:
    """
    Creates an HTTPX client with adaptive moderate/heavy proxy configuration.
    If PROXY_URL is set in environment, it routes all traffic through it.
    Otherwise, it makes a direct connection.
    """
    headers = {
        "User-Agent": random.choice(USER_AGENTS),
        "Accept-Language": "en-US,en;q=0.9",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
        "Cache-Control": "max-age=0"
    }
    
    proxy_url = os.getenv("PROXY_URL")
    if proxy_url:
        print(f"🌐 [Heavy Mode] Routing request through proxy: {proxy_url}")
        proxies = {
            "http://": proxy_url,
            "https://": proxy_url
        }
        return httpx.Client(headers=headers, proxies=proxies, timeout=15.0, follow_redirects=True)
    else:
        print("🔌 [Moderate Mode] Routing request directly (no proxy)")
        return httpx.Client(headers=headers, timeout=10.0, follow_redirects=True)

def extract_yt_initial_data(html: str) -> dict:
    """
    Resiliently extracts the embedded ytInitialData JSON object from YouTube page source.
    Uses brace-matching logic to guarantee perfect boundaries.
    """
    start_keys = [
        "ytInitialData = ",
        'window["ytInitialData"] = ',
        "window['ytInitialData'] = "
    ]
    
    start_idx = -1
    for key in start_keys:
        start_idx = html.find(key)
        if start_idx != -1:
            # Shift past the key string to locate the JSON payload
            start_idx += len(key)
            break
            
    if start_idx == -1:
        raise ValueError("Could not find ytInitialData script signature in YouTube page source.")
        
    brace_idx = html.find("{", start_idx)
    if brace_idx == -1:
        raise ValueError("Could not find opening brace for ytInitialData JSON.")
        
    # Count brace depth to extract complete block
    depth = 0
    in_string = False
    escape = False
    
    for i in range(brace_idx, len(html)):
        char = html[i]
        if escape:
            escape = False
            continue
        if char == '\\':
            escape = True
            continue
        if char == '"':
            in_string = not in_string
            continue
        if not in_string:
            if char == '{':
                depth += 1
            elif char == '}':
                depth -= 1
                if depth == 0:
                    json_str = html[brace_idx:i+1]
                    return json.loads(json_str)
                    
    raise ValueError("Unbalanced braces in ytInitialData JSON segment.")

# Pydantic Schemas for OpenAPI output
class ChannelMetadata(BaseModel):
    handle: str
    display_name: str
    subscriber_count: str
    video_count: str
    avatar_url: str
    banner_url: str

class VideoItem(BaseModel):
    id: str
    title: str
    view_count: str
    published_time: str
    length: str
    thumbnail_url: str

class WatchVideoData(BaseModel):
    id: str
    title: str
    views: str
    likes: str
    description: str
    tags: List[str]

def recursive_get_strings(obj) -> list:
    """Recursively extracts all non-empty strings from a nested dict/list structure."""
    res = []
    if isinstance(obj, dict):
        for v in obj.values():
            res.extend(recursive_get_strings(v))
    elif isinstance(obj, list):
        for item in obj:
            res.extend(recursive_get_strings(item))
    elif isinstance(obj, str):
        if obj.strip():
            res.append(obj.strip())
    return res

@app.get("/channel/{handle}", response_model=ChannelMetadata)
def get_channel(handle: str = Path(..., description="YouTube channel handle (e.g. @Google)")):
    """
    Scrapes public metadata of a YouTube channel on-demand.
    """
    clean_handle = handle if handle.startswith("@") else f"@{handle}"
    # Modern YouTube serves metadata directly on the home page
    url = f"https://www.youtube.com/{clean_handle}"
    
    try:
        with get_client() as client:
            response = client.get(url)
            if response.status_code == 429:
                raise HTTPException(status_code=429, detail="Too Many Requests. YouTube has rate-limited this IP.")
            if response.status_code != 200:
                raise HTTPException(status_code=response.status_code, detail=f"Failed to fetch YouTube page: HTTP {response.status_code}")
                
            html = response.text
            data = extract_yt_initial_data(html)
            
            # Extract header and metadata trees
            header = data.get("header", {}).get("pageHeaderRenderer", {})
            metadata = data.get("metadata", {}).get("channelMetadataRenderer", {})
            
            display_name = metadata.get("title", clean_handle)
            avatar_url = ""
            if "avatar" in metadata:
                avatar_url = metadata["avatar"].get("thumbnails", [{}])[-1].get("url", "")
                
            # Perform recursive search inside pageHeaderRenderer for stats and banner
            all_strings = recursive_get_strings(header)
            
            sub_count = "N/A"
            video_count = "N/A"
            banner_url = ""
            
            for s in all_strings:
                if "subscriber" in s.lower():
                    # Prefer human-readable version e.g. "14.3 million subscribers" over "14.3M subscribers"
                    if "million" in s.lower() or "thousand" in s.lower() or len(s) > len(sub_count) or sub_count == "N/A":
                        sub_count = s
                elif "video" in s.lower() and ("videos" in s.lower() or "video" in s.lower()):
                    video_count = s
                elif s.startswith("http") and "=w" in s:
                    banner_url = s
                    # Standard maximum size crop preferred
                    if "=w2560" in s:
                        pass
            
            # Fallback if banner was not found in header strings, check metadata channelMetadataRenderer
            if not banner_url and "banner" in header:
                banner_url = header["banner"].get("thumbnails", [{}])[-1].get("url", "")
                
            return ChannelMetadata(
                handle=clean_handle,
                display_name=display_name,
                subscriber_count=sub_count,
                video_count=video_count,
                avatar_url=avatar_url,
                banner_url=banner_url
            )
            
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Scraper error: {str(e)}")

@app.get("/channel/{handle}/videos", response_model=List[VideoItem])
def get_channel_videos(handle: str = Path(..., description="YouTube channel handle (e.g. @Google)")):
    """
    Scrapes the list of latest long-form videos published by the channel.
    """
    clean_handle = handle if handle.startswith("@") else f"@{handle}"
    url = f"https://www.youtube.com/{clean_handle}/videos"
    
    try:
        with get_client() as client:
            response = client.get(url)
            if response.status_code == 429:
                raise HTTPException(status_code=429, detail="Too Many Requests. Rate limited by YouTube.")
            if response.status_code != 200:
                raise HTTPException(status_code=response.status_code, detail=f"HTTP {response.status_code} from YouTube")
                
            html = response.text
            data = extract_yt_initial_data(html)
            
            # Traverse tabs to find the videos tab structure
            tabs = data.get("contents", {}).get("twoColumnBrowseResultsRenderer", {}).get("tabs", [])
            video_items = []
            
            videos_grid = None
            for tab in tabs:
                tab_renderer = tab.get("tabRenderer", {})
                content = tab_renderer.get("content", {})
                if "richGridRenderer" in content:
                    videos_grid = content["richGridRenderer"]
                    break
                    
            if not videos_grid:
                return []
                
            contents = videos_grid.get("contents", [])
            for item in contents:
                rich_item = item.get("richItemRenderer", {})
                
                # Check for modern lockupViewModel structure
                video_vm = rich_item.get("content", {}).get("lockupViewModel", {})
                if video_vm:
                    video_id = video_vm.get("contentId")
                    if not video_id:
                        continue
                        
                    title = "N/A"
                    try:
                        title = video_vm.get("metadata", {}).get("lockupMetadataViewModel", {}).get("title", {}).get("content", "N/A")
                    except:
                        pass
                        
                    all_strs = recursive_get_strings(video_vm)
                    
                    view_count = "0 views"
                    published_time = "N/A"
                    for s in all_strs:
                        if "views" in s.lower() and not s.startswith("BUTTON_VIEW"):
                            view_count = s
                        elif ("ago" in s.lower() or "streamed" in s.lower()) and not s.startswith("BUTTON_VIEW"):
                            published_time = s
                            
                    label = video_vm.get("rendererContext", {}).get("accessibilityContext", {}).get("label", "")
                    length = "N/A"
                    if label and title != "N/A":
                        title_idx = label.lower().find(title.lower())
                        if title_idx != -1:
                            length = label[title_idx + len(title):].strip()
                            
                    thumbnail_url = ""
                    try:
                        sources = video_vm.get("contentImage", {}).get("thumbnailViewModel", {}).get("image", {}).get("sources", [])
                        if sources:
                            thumbnail_url = sources[-1].get("url", "")
                    except:
                        pass
                        
                    video_items.append(
                        VideoItem(
                            id=video_id,
                            title=title,
                            view_count=view_count,
                            published_time=published_time,
                            length=length,
                            thumbnail_url=thumbnail_url
                        )
                    )
                    continue
                
                # Fallback to classic videoRenderer
                video = rich_item.get("content", {}).get("videoRenderer", {})
                if not video:
                    continue
                    
                video_id = video.get("videoId")
                title = video.get("title", {}).get("runs", [{}])[0].get("text", "N/A")
                
                view_count = "0 views"
                if "viewCountText" in video:
                    view_count = video["viewCountText"].get("simpleText") or video["viewCountText"].get("runs", [{}])[0].get("text", "0 views")
                    
                published_time = "N/A"
                if "publishedTimeText" in video:
                    published_time = video["publishedTimeText"].get("simpleText", "N/A")
                    
                length = "N/A"
                if "lengthText" in video:
                    length = video["lengthText"].get("simpleText", "N/A")
                    
                thumbnail_url = ""
                if "thumbnail" in video:
                    thumbnail_url = video["thumbnail"].get("thumbnails", [{}])[-1].get("url", "")
                    
                video_items.append(
                    VideoItem(
                        id=video_id,
                        title=title,
                        view_count=view_count,
                        published_time=published_time,
                        length=length,
                        thumbnail_url=thumbnail_url
                    )
                )
                
            return video_items
            
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Scraper error: {str(e)}")

@app.get("/video/{video_id}", response_model=WatchVideoData)
def get_video_data(video_id: str = Path(..., description="11-character YouTube video ID")):
    """
    Scrapes real-time views, likes, tags, and description for a specific video watch page.
    """
    url = f"https://www.youtube.com/watch?v={video_id}"
    
    try:
        with get_client() as client:
            response = client.get(url)
            if response.status_code == 429:
                raise HTTPException(status_code=429, detail="Too Many Requests. Rate limited by YouTube.")
            if response.status_code != 200:
                raise HTTPException(status_code=response.status_code, detail=f"HTTP {response.status_code} from YouTube")
                
            html = response.text
            data = extract_yt_initial_data(html)
            
            # Traverse watch metadata structure
            results = data.get("contents", {}).get("twoColumnWatchNextResults", {}).get("results", {}).get("results", {})
            contents = results.get("contents", [])
            
            video_primary = {}
            video_secondary = {}
            for item in contents:
                if "videoPrimaryInfoRenderer" in item:
                    video_primary = item["videoPrimaryInfoRenderer"]
                elif "videoSecondaryInfoRenderer" in item:
                    video_secondary = item["videoSecondaryInfoRenderer"]
                    
            title = video_primary.get("title", {}).get("runs", [{}])[0].get("text", "N/A")
            
            view_count = "N/A"
            if "viewCount" in video_primary:
                view_count = video_primary["viewCount"].get("videoViewCountRenderer", {}).get("viewCount", {}).get("simpleText", "N/A")
                
            # Extracts likes count from button view model or entities
            likes = "N/A"
            try:
                def find_likes(obj):
                    if isinstance(obj, dict):
                        if "segmentedLikeDislikeButtonViewModel" in obj:
                            vm = obj["segmentedLikeDislikeButtonViewModel"]
                            entity = vm.get("likeCountEntity", {})
                            if "expandedLikeCountIfLiked" in entity:
                                return entity["expandedLikeCountIfLiked"].get("content")
                            if "likeCountIfLiked" in entity:
                                return entity["likeCountIfLiked"].get("content")
                        for v in obj.values():
                            res = find_likes(v)
                            if res:
                                return res
                    elif isinstance(obj, list):
                        for item in obj:
                            res = find_likes(item)
                            if res:
                                return res
                    return None

                likes_res = find_likes(data)
                if likes_res:
                    likes = likes_res
            except:
                pass
                
            description = "N/A"
            try:
                desc_runs = video_secondary.get("attributedDescription", {}).get("content", "")
                if desc_runs:
                    description = desc_runs
                else:
                    description = video_secondary.get("description", {}).get("runs", [{}])[0].get("text", "N/A")
            except:
                pass
                
            # Extracts tags
            tags = []
            try:
                super_title = video_primary.get("superTitleLink", {}).get("runs", [])
                for run in super_title:
                    tag = run.get("text", "").strip()
                    if tag.startswith("#"):
                        tags.append(tag)
            except:
                pass
                
            return WatchVideoData(
                id=video_id,
                title=title,
                views=view_count,
                likes=likes,
                description=description,
                tags=tags
            )
            
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Scraper error: {str(e)}")

if __name__ == "__main__":
    import uvicorn
    # Expose microservice on port 8080 by default
    uvicorn.run(app, host="127.0.0.1", port=8080)
