#!/usr/bin/env python3
"""
Video and Image Compression Script
Compresses videos to under 100MB and images while maintaining quality using ffmpeg and PIL.
Uses two-pass encoding for optimal quality at target bitrate.

Requirements:
    pip install imageio-ffmpeg Pillow
"""

import subprocess
import sys
import os
import json
import re
from pathlib import Path
from PIL import Image

# Try to use imageio-ffmpeg which bundles ffmpeg binaries
try:
    import imageio_ffmpeg
    FFMPEG_PATH = imageio_ffmpeg.get_ffmpeg_exe()
    FFPROBE_PATH = FFMPEG_PATH.replace('ffmpeg', 'ffprobe')
except ImportError:
    # Fall back to system ffmpeg
    FFMPEG_PATH = 'ffmpeg'
    FFPROBE_PATH = 'ffprobe'



def get_video_duration(input_file):
    """Get video duration in seconds using ffprobe or ffmpeg."""
    # Try ffprobe first (more accurate)
    cmd_probe = [
        FFPROBE_PATH,
        '-v', 'error',
        '-show_entries', 'format=duration',
        '-of', 'json',
        input_file
    ]
    
    try:
        result = subprocess.run(cmd_probe, capture_output=True, text=True, check=True)
        data = json.loads(result.stdout)
        duration = float(data['format']['duration'])
        return duration
    except (subprocess.CalledProcessError, FileNotFoundError):
        # Fall back to ffmpeg
        cmd_ffmpeg = [
            FFMPEG_PATH,
            '-i', input_file,
            '-f', 'null',
            '-'
        ]
        try:
            result = subprocess.run(cmd_ffmpeg, capture_output=True, text=True)
            # Parse duration from stderr
            match = re.search(r'Duration: (\d{2}):(\d{2}):(\d{2}\.\d{2})', result.stderr)
            if match:
                hours, minutes, seconds = match.groups()
                duration = int(hours) * 3600 + int(minutes) * 60 + float(seconds)
                return duration
            else:
                raise ValueError("Could not parse duration from ffmpeg output")
        except Exception as e:
            print(f"Error getting video duration: {e}")
            sys.exit(1)


def calculate_target_bitrate(duration, target_size_mb=100):
    """
    Calculate target bitrate to achieve desired file size.
    
    Args:
        duration: Video duration in seconds
        target_size_mb: Target file size in MB (default: 100)
    
    Returns:
        Target video bitrate in kbps
    """
    # Convert MB to bits
    target_size_bits = target_size_mb * 8 * 1024 * 1024
    
    # Reserve space for audio (128 kbps)
    audio_bitrate_kbps = 128
    audio_size_bits = audio_bitrate_kbps * 1024 * duration
    
    # Calculate video bitrate
    video_size_bits = target_size_bits - audio_size_bits
    video_bitrate_kbps = int(video_size_bits / duration / 1024)
    
    # Add 5% safety margin to stay under target
    video_bitrate_kbps = int(video_bitrate_kbps * 0.95)
    
    return max(video_bitrate_kbps, 500)  # Minimum 500 kbps


def compress_video(input_file, output_file=None, target_size_mb=100):
    """
    Compress video using two-pass encoding.
    
    Args:
        input_file: Path to input video file
        output_file: Path to output file (optional)
        target_size_mb: Target file size in MB (default: 100)
    """
    input_path = Path(input_file)
    
    if not input_path.exists():
        print(f"Error: Input file '{input_file}' not found!")
        sys.exit(1)
    
    # Generate output filename if not provided
    if output_file is None:
        # Convert GIFs to MP4 for better compression
        if input_path.suffix.lower() == '.gif':
            output_file = input_path.stem + '_compressed.mp4'
        else:
            output_file = input_path.stem + '_compressed' + input_path.suffix
    
    output_path = Path(output_file)
    
    print(f"Analyzing video: {input_file}")
    duration = get_video_duration(str(input_path))
    print(f"Duration: {duration:.2f} seconds ({duration/60:.2f} minutes)")
    
    # Calculate target bitrate
    video_bitrate = calculate_target_bitrate(duration, target_size_mb)
    print(f"Target video bitrate: {video_bitrate} kbps")
    print(f"Target file size: ~{target_size_mb} MB")
    
    # Two-pass encoding for better quality
    log_file = "ffmpeg2pass"
    
    # First pass
    print("\n[1/2] Running first pass...")
    cmd_pass1 = [
        FFMPEG_PATH,
        '-i', str(input_path),
        '-c:v', 'libx264',
        '-preset', 'slow',  # Slower preset = better quality
        '-b:v', f'{video_bitrate}k',
        '-pass', '1',
        '-passlogfile', log_file,
        '-an',  # No audio in first pass
        '-f', 'null',
        '-y',
        'NUL' if sys.platform == 'win32' else '/dev/null'
    ]
    
    try:
        subprocess.run(cmd_pass1, check=True)
    except subprocess.CalledProcessError as e:
        print(f"Error during first pass: {e}")
        cleanup_pass_files(log_file)
        sys.exit(1)
    
    # Second pass
    print("[2/2] Running second pass...")
    cmd_pass2 = [
        FFMPEG_PATH,
        '-i', str(input_path),
        '-c:v', 'libx264',
        '-preset', 'slow',
        '-b:v', f'{video_bitrate}k',
        '-pass', '2',
        '-passlogfile', log_file,
        '-c:a', 'aac',
        '-b:a', '128k',
        '-movflags', '+faststart',  # Optimize for web streaming
        '-y',
        str(output_path)
    ]
    
    try:
        subprocess.run(cmd_pass2, check=True)
        print(f"\n✓ Compression complete!")
        print(f"Output file: {output_path}")
        
        # Display file sizes
        input_size = input_path.stat().st_size / (1024 * 1024)
        output_size = output_path.stat().st_size / (1024 * 1024)
        compression_ratio = (1 - output_size / input_size) * 100
        
        print(f"\nOriginal size: {input_size:.2f} MB")
        print(f"Compressed size: {output_size:.2f} MB")
        print(f"Compression: {compression_ratio:.1f}%")
        
    except subprocess.CalledProcessError as e:
        print(f"Error during second pass: {e}")
        sys.exit(1)
    finally:
        cleanup_pass_files(log_file)


def cleanup_pass_files(log_file):
    """Clean up temporary pass log files."""
    for file in Path('.').glob(f'{log_file}*'):
        try:
            file.unlink()
        except:
            pass


def compress_image(input_file, output_file, quality=85, max_size_mb=10):
    """
    Compress an image file.
    
    Args:
        input_file: Path to input image file
        output_file: Path to output file
        quality: JPEG quality (1-100, default: 85)
        max_size_mb: Maximum file size in MB (default: 10)
    """
    try:
        with Image.open(input_file) as img:
            # Convert RGBA to RGB if necessary (for JPEG)
            if img.mode in ('RGBA', 'LA', 'P'):
                background = Image.new('RGB', img.size, (255, 255, 255))
                if img.mode == 'P':
                    img = img.convert('RGBA')
                background.paste(img, mask=img.split()[-1] if img.mode in ('RGBA', 'LA') else None)
                img = background
            
            # Save with optimization
            output_path = Path(output_file)
            output_path.parent.mkdir(parents=True, exist_ok=True)
            
            # Try progressively lower quality until under max size
            current_quality = quality
            while current_quality > 10:
                img.save(output_file, 'JPEG', quality=current_quality, optimize=True)
                
                # Check file size
                output_size_mb = output_path.stat().st_size / (1024 * 1024)
                if output_size_mb <= max_size_mb:
                    break
                    
                current_quality -= 5
            
            input_size = Path(input_file).stat().st_size / (1024 * 1024)
            output_size = output_path.stat().st_size / (1024 * 1024)
            compression_ratio = (1 - output_size / input_size) * 100 if input_size > 0 else 0
            
            print(f"✓ Image compressed: {Path(input_file).name}")
            print(f"  Original: {input_size:.2f} MB -> Compressed: {output_size:.2f} MB ({compression_ratio:.1f}% reduction)")
            
    except Exception as e:
        print(f"Error compressing image {input_file}: {e}")


def main():
    if len(sys.argv) < 2:
        print("Usage: python compress_video.py <input_file> [output_file] [target_size_mb]")
        print("\nExamples:")
        print("  python compress_video.py video.mp4")
        print("  python compress_video.py video.mp4 compressed.mp4")
        print("  python compress_video.py video.mp4 compressed.mp4 50")
        sys.exit(1)
    
    input_file = sys.argv[1]
    output_file = sys.argv[2] if len(sys.argv) > 2 else None
    target_size_mb = int(sys.argv[3]) if len(sys.argv) > 3 else 100
    
    # Check if ffmpeg is available
    try:
        subprocess.run([FFMPEG_PATH, '-version'], 
                      capture_output=True, check=True)
    except (subprocess.CalledProcessError, FileNotFoundError):
        print("Error: ffmpeg is not installed!")
        print("\nPlease install via pip:")
        print("  pip install imageio-ffmpeg")
        print("\nOr install system ffmpeg from: https://ffmpeg.org/download.html")
        sys.exit(1)
    
    compress_video(input_file, output_file, target_size_mb)


if __name__ == '__main__':
    # Check if ffmpeg is available first
    try:
        subprocess.run([FFMPEG_PATH, '-version'], 
                      capture_output=True, check=True)
    except (subprocess.CalledProcessError, FileNotFoundError):
        print("Error: ffmpeg is not installed!")
        print("\nPlease install via pip:")
        print("  pip install imageio-ffmpeg")
        print("\nOr install system ffmpeg from: https://ffmpeg.org/download.html")
        sys.exit(1)
    
    # Get input directory from user
    print("=" * 60)
    print("Video and Image Compression Tool")
    print("=" * 60)
    input_dir = input("\nEnter the path to the folder containing videos/images to compress: ").strip()
    
    # Remove quotes if user pasted a path with quotes
    input_dir = input_dir.strip('"').strip("'")
    
    source_dir = Path(input_dir)
    if not source_dir.exists() or not source_dir.is_dir():
        print(f"Error: Directory '{source_dir}' does not exist or is not a directory.")
        sys.exit(1)
    
    # Create output directories in the project folder
    project_root = Path(__file__).parent
    videos_output_dir = project_root / "videos"
    pics_output_dir = project_root / "PICS"
    
    videos_output_dir.mkdir(parents=True, exist_ok=True)
    pics_output_dir.mkdir(parents=True, exist_ok=True)
    
    print(f"\nSource directory: {source_dir}")
    print(f"Videos will be saved to: {videos_output_dir}")
    print(f"Images will be saved to: {pics_output_dir}")
    print("\n" + "=" * 60)
    
    # File extensions
    video_extensions = [".mp4", ".mov", ".avi", ".mkv", ".webm", ".gif"]
    image_extensions = [".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".tif"]
    
    video_count = 0
    image_count = 0
    
    # Process all files in the source directory
    for file_path in source_dir.glob("*"):
        if not file_path.is_file():
            continue
        
        file_ext = file_path.suffix.lower()
        
        # Process videos
        if file_ext in video_extensions:
            video_count += 1
            file_size_mb = file_path.stat().st_size / (1024 * 1024)
            
            print(f"\n[VIDEO {video_count}] Processing: {file_path.name} ({file_size_mb:.2f} MB)")
            
            # Determine output filename
            if file_ext in ['.gif', '.mov', '.avi', '.mkv', '.webm']:
                output_file = videos_output_dir / f"{file_path.stem}.mp4"
            else:
                output_file = videos_output_dir / file_path.name
            
            # Skip if already compressed and exists
            if output_file.exists():
                print(f"  Skipping - output already exists: {output_file.name}")
                continue
            
            try:
                compress_video(str(file_path), str(output_file), 100)
            except Exception as e:
                print(f"  Failed to compress {file_path.name}: {e}")
        
        # Process images
        elif file_ext in image_extensions:
            image_count += 1
            file_size_mb = file_path.stat().st_size / (1024 * 1024)
            
            print(f"\n[IMAGE {image_count}] Processing: {file_path.name} ({file_size_mb:.2f} MB)")
            
            # Always save as .jpg for compression
            output_file = pics_output_dir / f"{file_path.stem}.jpg"
            
            # Skip if already exists
            if output_file.exists():
                print(f"  Skipping - output already exists: {output_file.name}")
                continue
            
            try:
                compress_image(str(file_path), str(output_file))
            except Exception as e:
                print(f"  Failed to compress {file_path.name}: {e}")
    
    print("\n" + "=" * 60)
    print("Compression Complete!")
    print(f"Videos processed: {video_count}")
    print(f"Images processed: {image_count}")
    print(f"\nOutput locations:")
    print(f"  Videos: {videos_output_dir}")
    print(f"  Images: {pics_output_dir}")
    print("=" * 60)

