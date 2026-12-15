INSERT IGNORE INTO products
  (id, name, category, price_cents, quantity, description, accent, badge, image_url, source_url)
VALUES
  ('ram-ddr5', 'Patriot Viper Venom DDR5 16GB', 'Memory', 24499, 22,
   '16GB (2x8GB) - DDR5-6000 - CL36 - XMP 3.0 and EXPO', '#b9ff47', 'RAM',
   'https://m.media-amazon.com/images/I/812JNZYiTbL._AC_SL1500_.jpg',
   'https://www.amazon.com/dp/B0GJ81P1YP'),
  ('forge-pc', 'Alienware Aurora ACT1250', 'Prebuilt PCs', 334998, 7,
   'RTX 5080 - Intel Core Ultra 9 285 - 32GB DDR5 - 1TB SSD', '#ff765e', 'PC',
   'https://m.media-amazon.com/images/I/71MvbQRvOuL._AC_SL1500_.jpg',
   'https://www.amazon.com/dp/B0F9MPVT38'),
  ('rtx-5090', 'ASUS TUF Gaming GeForce RTX 5090 OC', 'Graphics', 329999, 3,
   '32GB GDDR7 - Factory overclocked - Multi-fan cooling', '#9d87ff', 'GPU',
   'https://m.media-amazon.com/images/I/71JJ-iwHvXL._AC_SL1500_.jpg',
   'https://www.amazon.com/dp/B0HRFWG2XN'),
  ('intel-processor', 'Intel Core Ultra 7 270K Plus', 'Processors', 39999, 12,
   '24 cores (8 P-cores + 16 E-cores) - Up to 5.5GHz', '#61d9ef', 'CPU',
   'https://m.media-amazon.com/images/I/610BypdXLWL._AC_SL1500_.jpg',
   'https://www.amazon.com/dp/B0GMLJCBBM'),
  ('arctic-cooler', 'ARCTIC Liquid Freezer III Pro 360 A-RGB', 'Cooling', 11999, 14,
   '360mm AIO - A-RGB - LGA1851, LGA1700, AM4 and AM5', '#ffb44d', 'AIO',
   'https://m.media-amazon.com/images/I/61lSHQayebL._SL1500_.jpg',
   'https://www.amazon.com/dp/B0DLWFCVSD');
