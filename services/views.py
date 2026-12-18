import os
import time

from django.shortcuts import get_object_or_404, render
from selenium import webdriver
from selenium.common.exceptions import NoSuchElementException, TimeoutException
from selenium.webdriver.common.by import By
from selenium.webdriver.firefox.options import Options as FirefoxOptions
from selenium.webdriver.firefox.service import Service as FirefoxService
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from services.forms import QueryForm
from services.models import Query
from services.utils import (
    click_element_with_js,
    create_query,
    fill_letter_check_value,
    gather_into_lst_without_pagination,
    get_filters,
    pars_search,
    scroll_into_view,
)

WB_CATALOG_URL = 'https://wildberries.ru'
GECKODRIVER_PATH = os.getenv('GECKODRIVER_PATH', '/snap/bin/geckodriver')
MAX_WB_PAGES = 7


def _create_firefox_driver():
    service = FirefoxService(executable_path=GECKODRIVER_PATH)
    options = FirefoxOptions()
    return webdriver.Firefox(service=service, options=options)


def _save_and_get_context(parsed_items, context):
    create_query(parsed_items)
    return get_filters(Query, context)


def get_category_from_search(request):
    if request.method == 'POST':
        form = QueryForm(request.POST)
        if form.is_valid():
            category = form.cleaned_data['category']
            max_items = form.cleaned_data['max_number_for_analitic']
            pars_lst = pars_search(category)
            context = {
                'pars_lst': pars_lst,
                'num': max_items,
            }
            return render(request, 'services/templates/first.html', context=context)
    else:
        form = QueryForm()

    return render(request, 'services/templates/first.html', context={'form': form})


def pars_wb(request, category, num):
    parsed_items = []
    context = {}
    driver = _create_firefox_driver()

    try:
        driver.get(url=WB_CATALOG_URL)
        wait = WebDriverWait(driver, timeout=60)

        search_box = wait.until(EC.presence_of_element_located((By.ID, 'searchInput')))
        fill_letter_check_value(driver, search_box, category)

        apply_btn = WebDriverWait(driver, 40).until(
            EC.visibility_of_element_located((By.ID, 'applySearchBtn'))
        )
        apply_btn.click()

        parsed_items = gather_into_lst_without_pagination(driver, parsed_items)

        try:
            pagination_links = wait.until(
                EC.presence_of_all_elements_located((By.CLASS_NAME, 'pagination-item'))
            )
        except TimeoutException:
            pagination_links = []

        max_steps = min(len(pagination_links), MAX_WB_PAGES)

        for page_index in range(1, max_steps):
            if len(parsed_items) >= num:
                break

            try:
                pagination_links = driver.find_elements(By.CLASS_NAME, 'pagination-item')
                if page_index >= len(pagination_links):
                    break

                scroll_into_view(driver=driver, element=pagination_links[page_index])
                click_element_with_js(driver, pagination_links[page_index])
                time.sleep(5)

                parsed_items = gather_into_lst_without_pagination(driver, parsed_items)
            except (NoSuchElementException, IndexError):
                break

        if parsed_items:
            context = _save_and_get_context(parsed_items, context)

    finally:
        driver.quit()

    return render(request, 'services/templates/first.html', context=context)


def item_detail(request, item_pk):
    obj = get_object_or_404(Query, id=item_pk)
    artikul = obj.article_uniq[1:]
    return render(request, 'services/templates/item_detail.html', context={'artikul': artikul})
