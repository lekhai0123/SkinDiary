from google.cloud import storage

# Khởi tạo client ẩn danh (Anonymous) vì bucket là public
client = storage.Client.create_anonymous_client()
bucket = client.bucket("dx-scin-public-data")

# Liệt kê và tải các file trong folder dataset/
blobs = client.list_blobs("dx-scin-public-data", prefix="dataset/")
for blob in blobs:
    if not blob.name.endswith("/"):  # Bỏ qua thư mục rỗng
        local_path = blob.name
        # Tạo thư mục nếu chưa có và tải file
        import os
        os.makedirs(os.path.dirname(local_path), exist_ok=True)
        blob.download_to_filename(local_path)
        print(f"Downloaded: {local_path}")