import os
import re
import time

from selenium import webdriver
from selenium.common.exceptions import NoSuchElementException, TimeoutException
from selenium.webdriver.common.by import By
from selenium.webdriver.firefox.options import Options as FirefoxOptions
from selenium.webdriver.firefox.service import Service as FirefoxService
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from services.models import Query

WB_CATALOG_URL = 'https://wildberries.ru'
GECKODRIVER_PATH = os.getenv('GECKODRIVER_PATH', '/snap/bin/geckodriver')


def _create_firefox_driver():
    service = FirefoxService(executable_path=GECKODRIVER_PATH)
    options = FirefoxOptions()
    return webdriver.Firefox(service=service, options=options)


def scroll_down_by_pixels(driver, pixels=1500):
    """Прокручивает страницу вниз на заданное количество пикселей."""
    driver.execute_script(f'window.scrollBy(0, {pixels});')


def scroll_into_view(driver, element):
    """Прокручивает страницу до появления элемента в области видимости."""
    driver.execute_script('arguments[0].scrollIntoView(true);', element)


def click_element_with_js(driver, element):
    """Кликает по элементу через JavaScript."""
    driver.execute_script('arguments[0].click();', element)


def fill_letter_check_value(driver, search_box, value):
    """Посимвольно заполняет поисковую строку с проверкой итогового значения."""
    current_text = ''
    for char in value:
        current_text += char
        time.sleep(0.2)
        try:
            search_box.send_keys(char)
            if search_box.get_attribute('value') != current_text:
                driver.execute_script(
                    'arguments[0].value = arguments[1];',
                    search_box,
                    current_text,
                )
        except TimeoutException:
            continue


def pars_search(value):
    """Возвращает список автоподсказок поисковика Wildberries по запросу."""
    driver = _create_firefox_driver()
    parsed_lst = []

    try:
        driver.get(url=WB_CATALOG_URL)
        wait = WebDriverWait(driver, timeout=60)
        search_box = wait.until(EC.presence_of_element_located((By.ID, 'searchInput')))
        search_box.clear()
        driver.execute_script("arguments[0].value = '';", search_box)

        fill_letter_check_value(driver, search_box, value)

        wait.until(
            lambda d: len(d.find_elements(By.CSS_SELECTOR, '.autocomplete__phrase')) > 0
        )
        WebDriverWait(driver, 10).until(
            EC.visibility_of_all_elements_located((By.CSS_SELECTOR, '.autocomplete__phrase'))
        )

        apply_search_button = WebDriverWait(driver, 60).until(
            EC.element_to_be_clickable((By.ID, 'applySearchBtn'))
        )
        apply_search_button.click()

        try:
            WebDriverWait(driver, 10).until(
                EC.presence_of_all_elements_located((By.CSS_SELECTOR, '.autocomplete__phrase'))
            )
            elements = driver.find_elements(By.CSS_SELECTOR, '.autocomplete__phrase')
            parsed_lst = [variant.text for variant in elements]
        except TimeoutException:
            parsed_lst = [value]

    finally:
        driver.quit()

    return parsed_lst


def str_fm_domelement(domelement, id_value):
    """Извлекает данные карточки товара из DOM-элемента."""
    title = domelement.find_element(By.CSS_SELECTOR, '.product-card__name').text.strip('/')

    price_basic = domelement.find_element(By.CSS_SELECTOR, '.price__lower-price').text.strip('₽')
    price_basic = re.sub(r'\s+', '', price_basic)

    price_total = domelement.find_element(By.TAG_NAME, 'del').text.strip('₽')
    price_total = re.sub(r'\s+', '', price_total)

    rating = domelement.find_element(By.CSS_SELECTOR, '.address-rate-mini').text.strip()
    rating = re.sub(r'\s+', '', rating).replace(',', '.')

    views_raw = domelement.find_element(By.CSS_SELECTOR, '.product-card__count').text
    views_clean = re.sub(r'[^\d]', '', views_raw)
    views = int(views_clean) if views_clean else 0

    return (title, price_basic, price_total, rating, views, id_value)


def gather_into_lst_without_pagination(driver, parsed_items):
    """Собирает карточки товаров с текущей страницы без дубликатов."""
    wait = WebDriverWait(driver, timeout=40)
    driver.implicitly_wait(2)
    products = wait.until(EC.presence_of_all_elements_located((By.CLASS_NAME, 'product-card__wrapper')))
    elements = wait.until(EC.presence_of_all_elements_located((By.CSS_SELECTOR, 'article.j-card-item')))
    id_list = [element.get_attribute('id') for element in elements]

    existing = set(parsed_items)
    for product, item_id in zip(products, id_list):
        item_tuple = str_fm_domelement(product, item_id)
        if item_tuple not in existing:
            parsed_items.append(item_tuple)
            existing.add(item_tuple)

    return parsed_items


def create_query(parsed_items):
    """Сохраняет или обновляет спарсенные товары в базе данных."""
    for title, price_total, price_basic, rating, views, article_uniq in parsed_items:
        safe_rating = float(rating) if rating != '' else 0.0
        safe_views = views if isinstance(views, int) else 0

        Query.objects.update_or_create(
            article_uniq=article_uniq,
            defaults={
                'title': title,
                'price_total': price_total,
                'price_basic': price_basic,
                'rating': safe_rating,
                'views': safe_views,
            },
        )


def get_filters(my_model, context):
    """Добавляет в контекст отсортированные выборки товаров."""
    base_qs = my_model.objects.all()
    context['qs_rating'] = base_qs.order_by('rating')
    context['qs_rating_desc'] = base_qs.order_by('-rating')
    context['qs_price_total'] = base_qs.order_by('price_total')
    context['qs_views'] = base_qs.order_by('views')
    context['qs_price_total_views_rating'] = base_qs.order_by('price_total', 'views', 'rating')
    context['qs_rating_views_price_total'] = base_qs.order_by('rating', 'views', 'price_total')
    return context
