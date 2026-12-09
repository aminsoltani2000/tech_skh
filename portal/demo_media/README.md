# فایل‌های نمونه (فقط برای تست ظاهر)

اجرا:  python manage.py seed_demo_data   (یک بار)   ←   python manage.py seed_demo_media

## جایگزینی با فایل خودتان
- عکس: یک JPG واقعی را با همان نام داخل images/ بگذارید (مثلاً images/news-teacher-ai.jpg) → دوباره seed_demo_media
- فیلم: فایل mp4 خودتان را با نام video/demo-clip-1.mp4 یا demo-clip-2.mp4 بگذارید (H.264؛ برای تست زیر ۲۰ مگابایت)
- PDF: همین‌طور در pdf/ با همان نام
- برای دیدن فایل جدید، پیش از اجرا:  python manage.py seed_demo_media --clear

## فیلم از آپارات/یوتیوب (بدون آپلود)
داشبورد ← خبر/وبینار/محتوا ← ویرایش ← پیوست‌ها ← «+ افزودن ردیف» ← نوع: فیلم ← «نشانی خارجی» = https://www.aparat.com/v/xxxxx
