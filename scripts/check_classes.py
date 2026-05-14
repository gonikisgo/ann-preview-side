from class_mapping import ClassDictionary
cd = ClassDictionary()
for i in [0, 1, 2, 3, 388, 999]:
    print(f"{i}: get_class_name={cd.get_class_name(i)}, get_custom={cd.get_custom_class_name(i)}")
